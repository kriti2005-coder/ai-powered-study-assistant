import os
import json
import uuid
import hashlib
from typing import Optional

import pymupdf
from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import (
    get_db,
    User,
    Document,
    ChatMessage,
    QuizResult,
    QuizSession
)

from auth import (
    hash_password,
    verify_password,
    create_access_token,
    get_current_user
)

from rag_utils import (
    split_text,
    search_chunks,
    generate_answer,
    generate_quiz,
    evaluate_quiz,
    generate_summary,
    chat_with_pdf,
    get_groq_client,
    get_gemini_client,
    GENERATION_MODEL
)

load_dotenv()

# ==========================================
# 1. FASTAPI APPLICATION
# ==========================================

app = FastAPI(
    title="AI Powered Study Assistant",
    version="6.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

documents_cache = {}


# ==========================================
# 2. REQUEST MODELS
# ==========================================

class SignupRequest(BaseModel):
    name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class Question(BaseModel):
    question: str
    document_id: Optional[str] = None


class QuizSubmission(BaseModel):
    answers: dict[str, str]
    quiz_id: Optional[str] = None


class ChatRequest(BaseModel):
    session_id: str = "default"
    question: str
    document_id: Optional[str] = None


class ChatResetRequest(BaseModel):
    session_id: str = "default"
    document_id: Optional[str] = None


class DocumentRequest(BaseModel):
    document_id: Optional[str] = None


# ==========================================
# 3. AUTHENTICATION
# ==========================================

@app.post("/signup")
def signup(data: SignupRequest, db: Session = Depends(get_db)):

    existing_user = db.query(User).filter(
        User.email == data.email.lower().strip()
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="An account with this email already exists."
        )

    if len(data.password) < 8:
        raise HTTPException(
            status_code=400,
            detail="Password must contain at least 8 characters."
        )

    new_user = User(
        name=data.name.strip(),
        email=data.email.lower().strip(),
        password_hash=hash_password(data.password)
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return {
        "message": "Account created successfully.",
        "user": {
            "id": new_user.id,
            "name": new_user.name,
            "email": new_user.email
        }
    }


@app.post("/login")
def login(data: LoginRequest, db: Session = Depends(get_db)):

    user = db.query(User).filter(
        User.email == data.email.lower().strip()
    ).first()

    if not user or not verify_password(
        data.password,
        user.password_hash
    ):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password."
        )

    token = create_access_token(user.id)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email
        }
    }


@app.get("/me")
def get_my_profile(
    current_user: User = Depends(get_current_user)
):

    return {
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email
    }


# ==========================================
# 4. HELPER FUNCTIONS
# ==========================================

def get_owned_document(
    document_id: Optional[str],
    current_user: User,
    db: Session
):

    query = db.query(Document).filter(
        Document.user_id == current_user.id
    )

    if document_id:
        document = query.filter(
            Document.document_id == document_id
        ).first()
    else:
        document = query.order_by(
            Document.created_at.desc()
        ).first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found. Please upload a PDF first."
        )

    return document


def load_document_chunks(document: Document):

    document_id = document.document_id

    if document_id in documents_cache:
        return documents_cache[document_id]

    if not os.path.exists(document.file_path):
        raise HTTPException(
            status_code=404,
            detail="The PDF file could not be found."
        )

    try:
        pdf = pymupdf.open(document.file_path)

        extracted_text = "\n".join(
            page.get_text() for page in pdf
        )

        pdf.close()

        if not extracted_text.strip():
            raise HTTPException(
                status_code=400,
                detail="No readable text was found in this PDF."
            )

        chunks = split_text(
            extracted_text,
            chunk_size=120,
            overlap=30
        )

        documents_cache[document_id] = chunks

        return chunks

    except HTTPException:
        raise

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Could not process the PDF: {str(error)}"
        )


# ==========================================
# 5. BASIC ROUTES
# ==========================================

@app.get("/")
def home():

    return {
        "message": "AI Powered Study Assistant API is running.",
        "version": "6.1.0"
    }


@app.get("/health")
def health(db: Session = Depends(get_db)):

    try:
        get_groq_client()
        get_gemini_client()

        return {
            "status": "healthy",
            "database": "connected",
            "groq": "configured",
            "gemini": "configured",
            "total_documents": db.query(Document).count()
        }

    except Exception as error:
        return {
            "status": "error",
            "detail": str(error)
        }


# ==========================================
# 6. UPLOAD PDF WITH DUPLICATE DETECTION
# ==========================================

@app.post("/upload-pdf")
async def upload_pdf(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    filename = os.path.basename(
        file.filename or "document.pdf"
    )

    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Please upload a PDF file."
        )

    contents = await file.read()

    if not contents:
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is empty."
        )

    if len(contents) > 20 * 1024 * 1024:
        raise HTTPException(
            status_code=400,
            detail="File size must be less than 20 MB."
        )

    # Generate SHA-256 hash of the uploaded PDF.
    file_hash = hashlib.sha256(contents).hexdigest()

    # Check existing PDFs belonging to this user.
    existing_documents = db.query(Document).filter(
        Document.user_id == current_user.id
    ).all()

    for document in existing_documents:

        if not os.path.exists(document.file_path):
            continue

        try:
            with open(document.file_path, "rb") as existing_file:
                existing_hash = hashlib.sha256(
                    existing_file.read()
                ).hexdigest()

            if existing_hash == file_hash:

                return {
                    "message": "This PDF has already been uploaded.",
                    "duplicate": True,
                    "document_id": document.document_id,
                    "filename": document.filename,
                    "pages": document.pages,
                    "characters_extracted": document.characters_extracted,
                    "total_chunks": document.total_chunks
                }

        except OSError:
            continue

    document_id = str(uuid.uuid4())

    user_folder = os.path.join(
        UPLOAD_FOLDER,
        str(current_user.id)
    )

    os.makedirs(user_folder, exist_ok=True)

    file_path = os.path.join(
        user_folder,
        f"{document_id}.pdf"
    )

    try:

        # Read and process the PDF.
        pdf = pymupdf.open(
            stream=contents,
            filetype="pdf"
        )

        extracted_text = "\n".join(
            page.get_text() for page in pdf
        )

        pages = len(pdf)
        pdf.close()

        if not extracted_text.strip():
            raise HTTPException(
                status_code=400,
                detail="No readable text was found in this PDF."
            )

        chunks = split_text(
            extracted_text,
            chunk_size=120,
            overlap=30
        )

        if not chunks:
            raise HTTPException(
                status_code=400,
                detail="Could not create searchable content from this PDF."
            )

        # Save the PDF after successful processing.
        with open(file_path, "wb") as pdf_file:
            pdf_file.write(contents)

        new_document = Document(
            document_id=document_id,
            user_id=current_user.id,
            filename=filename,
            file_path=file_path,
            pages=pages,
            characters_extracted=len(extracted_text),
            total_chunks=len(chunks),
            summary=None
        )

        db.add(new_document)
        db.commit()
        db.refresh(new_document)

        documents_cache[document_id] = chunks

        return {
            "message": "PDF uploaded and processed successfully.",
            "duplicate": False,
            "document_id": document_id,
            "filename": filename,
            "pages": pages,
            "characters_extracted": len(extracted_text),
            "total_chunks": len(chunks)
        }

    except HTTPException:
        db.rollback()

        if os.path.exists(file_path):
            os.remove(file_path)

        raise

    except Exception as error:
        db.rollback()

        if os.path.exists(file_path):
            os.remove(file_path)

        raise HTTPException(
            status_code=500,
            detail=f"PDF upload failed: {str(error)}"
        )


# ==========================================
# 7. LIST USER DOCUMENTS
# ==========================================

@app.get("/documents")
def get_documents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    user_documents = db.query(Document).filter(
        Document.user_id == current_user.id
    ).order_by(
        Document.created_at.desc()
    ).all()

    return {
        "documents": [
            {
                "document_id": document.document_id,
                "filename": document.filename,
                "pages": document.pages,
                "total_chunks": document.total_chunks,
                "has_summary": bool(document.summary),
                "created_at": (
                    document.created_at.isoformat()
                    if document.created_at else None
                )
            }
            for document in user_documents
        ]
    }

# ==========================================
# 7A. DELETE PDF DOCUMENT PERMANENTLY
# ==========================================

@app.delete("/documents/{document_id}")
def delete_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Find only a document owned by the logged-in user.
    document = db.query(Document).filter(
        Document.document_id == document_id,
        Document.user_id == current_user.id
    ).first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found or you do not have permission to delete it."
        )

    # Verify that the PDF is inside this user's uploads folder.
    user_folder = os.path.realpath(
        os.path.join(UPLOAD_FOLDER, str(current_user.id))
    )

    file_path = os.path.realpath(document.file_path)

    try:
        if os.path.commonpath([user_folder, file_path]) != user_folder:
            raise HTTPException(
                status_code=400,
                detail="Invalid document file location."
            )
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid document file location."
        )

    # Delete related records first.
    db.query(ChatMessage).filter(
        ChatMessage.user_id == current_user.id,
        ChatMessage.document_id == document_id
    ).delete(synchronize_session=False)

    db.query(QuizResult).filter(
        QuizResult.user_id == current_user.id,
        QuizResult.document_id == document_id
    ).delete(synchronize_session=False)

    db.query(QuizSession).filter(
        QuizSession.user_id == current_user.id,
        QuizSession.document_id == document_id
    ).delete(synchronize_session=False)

    filename = document.filename

    # Delete the document record.
    db.delete(document)

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not delete the document from the database."
        )

    # Remove its cached AI text chunks.
    documents_cache.pop(document_id, None)

    # Delete the actual PDF file.
    file_deleted = True

    try:
        if os.path.isfile(file_path):
            os.remove(file_path)
    except OSError:
        file_deleted = False

    return {
        "message": (
            "Document deleted successfully."
            if file_deleted
            else "Document removed from the database, but its physical PDF file could not be deleted."
        ),
        "document_id": document_id,
        "filename": filename,
        "file_deleted": file_deleted
    }


# ==========================================
# 8. ASK QUESTIONS ABOUT PDF
# ==========================================

@app.post("/ask")
def ask_question(
    data: Question,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    document = get_owned_document(
        data.document_id,
        current_user,
        db
    )

    chunks = load_document_chunks(document)

    relevant_chunks = search_chunks(
        chunks,
        data.question,
        top_k=3
    )

    if not relevant_chunks or relevant_chunks[0].get(
        "final_score", 0
    ) < 0.35:

        return {
            "answer": "I could not find relevant information about this question in the uploaded PDF. Please try asking something related to the document.",
            "document_id": document.document_id
        }

    answer = generate_answer(
        data.question,
        relevant_chunks
    )

    return {
        "answer": answer,
        "document_id": document.document_id
    }


# ==========================================
# 9. GENERATE QUIZ
# ==========================================

@app.post("/generate-quiz")
def create_quiz(
    data: Optional[DocumentRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    document = get_owned_document(
        data.document_id if data else None,
        current_user,
        db
    )

    chunks = load_document_chunks(document)

    quiz_data = generate_quiz(
        chunks,
        num_questions=5
    )

    questions = quiz_data.get("questions", [])

    if not questions:
        raise HTTPException(
            status_code=500,
            detail="Could not generate quiz questions."
        )

    quiz_id = str(uuid.uuid4())

    quiz_session = QuizSession(
        quiz_id=quiz_id,
        user_id=current_user.id,
        document_id=document.document_id,
        questions_json=json.dumps(questions)
    )

    db.add(quiz_session)
    db.commit()

    safe_questions = []

    for question in questions:
        safe_questions.append({
            "question": question.get("question"),
            "options": question.get("options")
        })

    return {
        "quiz_id": quiz_id,
        "document_id": document.document_id,
        "questions": safe_questions
    }


# ==========================================
# 10. SUBMIT AND SAVE QUIZ RESULTS
# ==========================================

@app.post("/submit-quiz")
def submit_quiz(
    data: QuizSubmission,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    quiz_query = db.query(QuizSession).filter(
        QuizSession.user_id == current_user.id
    )

    if data.quiz_id:
        quiz_session = quiz_query.filter(
            QuizSession.quiz_id == data.quiz_id
        ).first()
    else:
        quiz_session = quiz_query.order_by(
            QuizSession.created_at.desc()
        ).first()

    if not quiz_session:
        raise HTTPException(
            status_code=404,
            detail="Quiz session not found. Please generate a new quiz."
        )

    document = get_owned_document(
        quiz_session.document_id,
        current_user,
        db
    )

    questions = json.loads(quiz_session.questions_json)

    result = evaluate_quiz(
        questions,
        data.answers
    )

    saved_result = QuizResult(
        user_id=current_user.id,
        document_id=document.document_id,
        total_questions=result["total_questions"],
        correct_answers=result["correct_answers"],
        incorrect_answers=result["incorrect_answers"],
        score=result["score"],
        percentage=result["percentage"],
        answers_json=json.dumps(data.answers),
        results_json=json.dumps(result["results"])
    )

    db.add(saved_result)
    db.delete(quiz_session)
    db.commit()

    return {
        "message": "Quiz submitted and result saved successfully.",
        "result_id": saved_result.id,
        **result
    }


# ==========================================
# 11. SUMMARIZE PDF
# ==========================================

@app.post("/summarize")
def summarize_pdf(
    data: Optional[DocumentRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    document = get_owned_document(
        data.document_id if data else None,
        current_user,
        db
    )

    if document.summary:
        return {
            "summary": document.summary,
            "document_id": document.document_id,
            "filename": document.filename
        }

    chunks = load_document_chunks(document)

    summary = generate_summary(chunks)

    if not summary:
        raise HTTPException(
            status_code=500,
            detail="Could not generate the PDF summary."
        )

    document.summary = summary
    db.commit()

    return {
        "summary": summary,
        "document_id": document.document_id,
        "filename": document.filename
    }


# ==========================================
# 12. CHAT WITH PDF
# ==========================================

@app.post("/chat")
def chat(
    data: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    document = get_owned_document(
        data.document_id,
        current_user,
        db
    )

    chunks = load_document_chunks(document)

    previous_messages = db.query(ChatMessage).filter(
        ChatMessage.user_id == current_user.id,
        ChatMessage.document_id == document.document_id,
        ChatMessage.session_id == data.session_id
    ).order_by(
        ChatMessage.created_at.desc()
    ).limit(10).all()

    previous_messages.reverse()

    chat_history = [
        {
            "role": message.role,
            "content": message.content
        }
        for message in previous_messages
    ]

    relevant_chunks = search_chunks(
        chunks,
        data.question,
        top_k=3
    )

    answer = chat_with_pdf(
        data.question,
        relevant_chunks,
        chat_history
    )

    student_message = ChatMessage(
        user_id=current_user.id,
        document_id=document.document_id,
        session_id=data.session_id,
        role="Student",
        content=data.question
    )

    assistant_message = ChatMessage(
        user_id=current_user.id,
        document_id=document.document_id,
        session_id=data.session_id,
        role="Assistant",
        content=answer
    )

    db.add(student_message)
    db.add(assistant_message)
    db.commit()

    return {
        "answer": answer,
        "session_id": data.session_id,
        "document_id": document.document_id,
        "conversation_messages": len(chat_history) + 2
    }


# ==========================================
# 13. RESET CHAT
# ==========================================

@app.post("/chat/reset")
def reset_chat(
    data: ChatResetRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    query = db.query(ChatMessage).filter(
        ChatMessage.user_id == current_user.id,
        ChatMessage.session_id == data.session_id
    )

    if data.document_id:

        get_owned_document(
            data.document_id,
            current_user,
            db
        )

        query = query.filter(
            ChatMessage.document_id == data.document_id
        )

    deleted_count = query.delete(
        synchronize_session=False
    )

    db.commit()

    return {
        "message": "Chat history reset successfully.",
        "deleted_messages": deleted_count,
        "session_id": data.session_id
    }