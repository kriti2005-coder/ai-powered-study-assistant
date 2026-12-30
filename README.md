# 📚 AI-Powered Study Assistant

An intelligent learning platform designed to make studying easier and more efficient using Artificial Intelligence. Students can upload PDF study materials, generate summaries, ask questions, and practice through automatically generated quizzes.

## 🚀 Project Overview

The AI-Powered Study Assistant is an academic project developed to help students understand and revise their study materials more effectively.

The application uses AI-powered document processing and Retrieval-Augmented Generation (RAG) to provide answers based on uploaded study notes.

## ✨ Key Features

- **PDF Upload:** Upload PDF study materials and extract their text.
- **AI-Powered Summarization:** Generate concise summaries of lengthy study notes.
- **Interactive AI Chatbot:** Ask questions about uploaded documents and receive relevant answers.
- **Automatic MCQ Generation:** Generate multiple-choice questions from study materials.
- **Quiz Evaluation:** Submit answers and receive scores and feedback.
- **User Authentication:** Secure signup and login functionality.
- **Personal Document Library:** Manage uploaded study documents.
- **Chat History:** Maintain conversations associated with study documents.

## 🛠️ Technologies Used

| Category | Technologies |
|---|---|
| Programming Language | Python |
| Backend Framework | FastAPI |
| Frontend | HTML, CSS, JavaScript |
| AI Text Generation | Groq API |
| Embeddings | Google Gemini API |
| Document Processing | PyMuPDF |
| Database | SQLAlchemy |
| Authentication | JWT |
| API Testing | FastAPI Swagger UI |
| Development Environment | Visual Studio Code |

## 🧠 How It Works

1. A student creates an account and logs in.
2. The student uploads a PDF document.
3. The backend extracts text from the PDF.
4. The extracted content is divided into smaller chunks.
5. Text embeddings are generated to support semantic retrieval.
6. When a student asks a question, relevant document content is retrieved.
7. The AI model generates an answer using the retrieved information.
8. Students can also generate MCQ quizzes and evaluate their performance.

## 🏗️ Project Structure

```text
ai-powered-study-assistant/
│
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── script.js
│
├── main.py
├── auth.py
├── database.py
├── rag_utils.py
├── reset_password.py
│
├── requirements.txt
├── .gitignore
└── README.md
```

## ⚙️ Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/kriti2005-coder/ai-powered-study-assistant.git
```

### 2. Navigate to the project directory

```bash
cd ai-powered-study-assistant
```

### 3. Create a virtual environment

```bash
python -m venv .venv
```

### 4. Activate the virtual environment

For Windows PowerShell:

```powershell
.venv\Scripts\Activate
```

### 5. Install dependencies

```bash
pip install -r requirements.txt
```

### 6. Configure environment variables

Create a `.env` file in the project root and configure the required API keys and application secrets according to the environment variables used in the source code.

Do not share or upload your API keys or secret credentials.

### 7. Run the FastAPI backend

```bash
uvicorn main:app --reload
```

### 8. Open the API documentation

Visit:

```text
http://127.0.0.1:8000/docs
```

The interactive Swagger UI can be used to explore and test the backend APIs.

Open the frontend through the configured local development setup.

## 🔌 API Functionalities

The backend provides endpoints for:

- User registration and login.
- Uploading PDF documents.
- Retrieving uploaded documents.
- Asking questions about study materials.
- Generating document summaries.
- Generating MCQ quizzes.
- Submitting quizzes and calculating scores.
- Managing chatbot conversations.
- Retrieving authenticated user information.

## 🎯 Project Objectives

- Make academic learning more interactive.
- Reduce the time required to revise lengthy study materials.
- Help students understand difficult topics.
- Provide personalized question-and-answer support.
- Encourage self-assessment through AI-generated quizzes.

## 🔮 Future Enhancements

- Support for additional document formats.
- Personalized learning recommendations.
- Advanced performance analytics.
- Improved summarization and contextual understanding.
- Integration of custom-trained AI/ML models.
- Deployment as a publicly accessible web application.

## 👩‍💻 Developed By

**Kriti Narang**

Master of Computer Applications (MCA) Student

**Project:** AI-Powered Study Assistant

**Primary Focus:** Artificial Intelligence and Machine Learning

---

⭐ If you find this project useful, consider giving the repository a star!

**GitHub Repository:**  
https://github.com/kriti2005-coder/ai-powered-study-assistant