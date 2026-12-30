
import json
import math
import os
import re
import html
from collections import Counter
from functools import lru_cache

from dotenv import load_dotenv
from groq import Groq
from google import genai
from google.genai import types

load_dotenv()


# =========================================================
# 1. MODEL CONFIGURATION
# =========================================================

GROQ_GENERATION_MODEL = os.getenv(
    "GROQ_GENERATION_MODEL",
    "openai/gpt-oss-120b"
)

# Compatibility with main.py
GENERATION_MODEL = GROQ_GENERATION_MODEL

EMBEDDING_MODEL = os.getenv(
    "GEMINI_EMBEDDING_MODEL",
    "gemini-embedding-001"
)

GEMINI_GENERATION_MODEL = os.getenv(
    "GEMINI_GENERATION_MODEL",
    "gemini-3.8-flash"
)

SYSTEM_INSTRUCTION = (
    "You are a helpful AI Study Assistant. Explain concepts accurately "
    "in simple, student-friendly language."
)


# =========================================================
# 2. API CLIENTS
# =========================================================

@lru_cache(maxsize=1)
def get_groq_client():

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is missing. Add your Groq key to the .env file."
        )

    return Groq(
        api_key=api_key.strip(),
        timeout=90.0,
        max_retries=0
    )


@lru_cache(maxsize=1)
def get_gemini_client():

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing. Add your Gemini key to the .env file."
        )

    return genai.Client(api_key=api_key.strip())


# =========================================================
# 3. TEXT GENERATION
# =========================================================

def _generate_with_groq(
    prompt,
    temperature=0.3,
    max_output_tokens=2048
):

    response = get_groq_client().chat.completions.create(
        model=GROQ_GENERATION_MODEL,
        messages=[
            {
                "role": "system",
                "content": SYSTEM_INSTRUCTION
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=temperature,
        max_completion_tokens=max_output_tokens
    )

    answer = response.choices[0].message.content

    if not answer:
        raise RuntimeError("Groq returned an empty response.")

    return answer.strip()


def _generate_with_gemini(
    prompt,
    temperature=0.3,
    max_output_tokens=2048
):

    response = get_gemini_client().models.generate_content(
        model=GEMINI_GENERATION_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=temperature,
            max_output_tokens=max_output_tokens
        )
    )

    answer = response.text

    if not answer:
        raise RuntimeError("Gemini returned an empty response.")

    return answer.strip()


def _is_rate_limit_error(error):

    return (
        getattr(error, "status_code", None) == 429
        or error.__class__.__name__ == "RateLimitError"
    )


def generate_text(
    prompt,
    temperature=0.3,
    provider="groq",
    max_output_tokens=2048,
    fallback_to_gemini=True
):

    selected_provider = (provider or "groq").strip().lower()

    if selected_provider == "gemini":

        return _generate_with_gemini(
            prompt,
            temperature,
            max_output_tokens
        )

    if selected_provider != "groq":
        raise ValueError(
            "provider must be either 'groq' or 'gemini'."
        )

    try:

        return _generate_with_groq(
            prompt,
            temperature,
            max_output_tokens
        )

    except Exception as groq_error:

        if (
            not fallback_to_gemini
            or not _is_rate_limit_error(groq_error)
        ):
            raise

        try:

            return _generate_with_gemini(
                prompt,
                temperature,
                max_output_tokens
            )

        except Exception as gemini_error:

            raise RuntimeError(
                "Groq reached its rate limit, and Gemini fallback also failed. "
                f"Groq error: {groq_error}. "
                f"Gemini error: {gemini_error}"
            ) from gemini_error


# =========================================================
# 4. GEMINI EMBEDDINGS
# =========================================================

def embed_texts(texts, task_type):

    if not texts:
        return []

    client = get_gemini_client()

    all_vectors = []
    batch_size = 32

    for start in range(0, len(texts), batch_size):

        batch = texts[start:start + batch_size]

        response = client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=batch,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=768
            )
        )

        if not response.embeddings:
            raise RuntimeError(
                "Gemini did not return text embeddings."
            )

        all_vectors.extend(
            [item.values for item in response.embeddings]
        )

    return all_vectors


# =========================================================
# 5. PDF TEXT CHUNKING
# =========================================================

def split_text(text, chunk_size=120, overlap=30):
    """
    Split PDF text into overlapping chunks while preserving
    original line breaks and spacing.
    """

    if not text or not text.strip():
        return []

    text = html.unescape(text)
    text = text.replace("\xa0", " ")

    word_matches = list(
        re.finditer(r"\S+", text)
    )

    if not word_matches:
        return []

    chunks = []
    step = max(1, chunk_size - overlap)

    for start in range(0, len(word_matches), step):

        end = min(
            start + chunk_size,
            len(word_matches)
        )

        start_position = word_matches[start].start()
        end_position = word_matches[end - 1].end()

        chunk_text = text[
            start_position:end_position
        ].strip()

        if chunk_text:
            chunks.append({
                "text": chunk_text,
                "embedding": None
            })

    vectors = embed_texts(
        [chunk["text"] for chunk in chunks],
        task_type="RETRIEVAL_DOCUMENT"
    )

    for chunk, vector in zip(chunks, vectors):
        chunk["embedding"] = vector

    return chunks


# =========================================================
# 6. SEMANTIC SEARCH
# =========================================================

def _cosine_similarity(vector_a, vector_b):

    dot = sum(
        a * b for a, b in zip(vector_a, vector_b)
    )

    norm_a = math.sqrt(
        sum(a * a for a in vector_a)
    )

    norm_b = math.sqrt(
        sum(b * b for b in vector_b)
    )

    if not norm_a or not norm_b:
        return 0.0

    return dot / (norm_a * norm_b)


def search_chunks(chunks, question, top_k=3):

    if not chunks:
        return []

    question_vector = embed_texts(
        [question],
        task_type="RETRIEVAL_QUERY"
    )[0]

    scored_chunks = []

    for chunk in chunks:

        vector = chunk.get("embedding")

        if vector is None:
            continue

        score = _cosine_similarity(
            question_vector,
            vector
        )

        scored = dict(chunk)

        scored["similarity"] = float(score)
        scored["final_score"] = float(score)

        scored_chunks.append(scored)

    scored_chunks.sort(
        key=lambda item: item["final_score"],
        reverse=True
    )

    return scored_chunks[:top_k]


# =========================================================
# 7. QUESTION ANSWERING
# =========================================================

def generate_answer(question, relevant_chunks):

    context = "\n\n".join(
        chunk["text"] for chunk in relevant_chunks
    )

    if context:

        prompt = f"""
Answer the student's question using the uploaded PDF context when relevant.

If the answer is not present in the PDF, clearly say:
"This information is not available in your uploaded PDF."

You may then provide a separate general explanation, clearly labelled
"General explanation".

Do not invent facts or claim general knowledge came from the PDF.

Use simple student-friendly language and examples where useful.

PDF CONTEXT:
{context}

STUDENT QUESTION:
{question}

ANSWER:
"""

    else:

        prompt = f"""
The uploaded PDF does not contain relevant information for this question.

Start by saying:
"This information is not available in your uploaded PDF."

Then provide a helpful general explanation in simple student-friendly language.

STUDENT QUESTION:
{question}

ANSWER:
"""

    return generate_text(
        prompt,
        temperature=0.2,
        provider="groq",
        max_output_tokens=2048,
        fallback_to_gemini=True
    )


# =========================================================
# 8. QUIZ JSON PROCESSING
# =========================================================

def _extract_json(text):

    cleaned = text.strip()

    cleaned = re.sub(
        r"^```(?:json)?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE
    )

    cleaned = re.sub(
        r"\s*```$",
        "",
        cleaned
    )

    try:

        return json.loads(cleaned)

    except json.JSONDecodeError:

        match = re.search(
            r"\{.*\}",
            cleaned,
            flags=re.DOTALL
        )

        if not match:
            raise ValueError(
                "The AI did not return valid JSON. "
                "Please generate the quiz again."
            )

        return json.loads(match.group(0))


def _select_quiz_chunks(chunks, max_chunks=12):

    if len(chunks) <= max_chunks:
        return chunks

    indexes = [
        round(
            i * (len(chunks) - 1) / (max_chunks - 1)
        )
        for i in range(max_chunks)
    ]

    return [
        chunks[index] for index in indexes
    ]


def generate_quiz(chunks, num_questions=5):

    if not chunks:
        raise ValueError(
            "No PDF content is available to generate a quiz."
        )

    selected_chunks = _select_quiz_chunks(
        chunks,
        max_chunks=12
    )

    selected_text = "\n\n".join(
        chunk["text"] for chunk in selected_chunks
    )

    prompt = f"""
Create exactly {num_questions} multiple-choice questions based only on the
study material below.

Return ONLY valid JSON in this exact structure:

{{
  "questions": [
    {{
      "question": "Question text",
      "options": {{
        "A": "Option A",
        "B": "Option B",
        "C": "Option C",
        "D": "Option D"
      }},
      "correct_answer": "A",
      "explanation": "Short explanation"
    }}
  ]
}}

Rules:
- Each question must have four options labelled A, B, C and D.
- correct_answer must be only A, B, C or D.
- Avoid duplicate questions.
- Make questions clear and appropriate for an MCA student.
- Do not add markdown or text outside the JSON.

STUDY MATERIAL:
{selected_text}
"""

    result_text = generate_text(
        prompt,
        temperature=0.3,
        provider="groq",
        max_output_tokens=2500,
        fallback_to_gemini=True
    )

    result = _extract_json(result_text)

    questions = result.get("questions", [])

    if not isinstance(questions, list) or not questions:
        raise ValueError(
            "The AI returned no quiz questions."
        )

    cleaned_questions = []

    for question in questions[:num_questions]:

        options = question.get("options", {})

        correct = str(
            question.get("correct_answer", "")
        ).strip().upper()

        if (
            not question.get("question")
            or not all(
                key in options
                for key in ("A", "B", "C", "D")
            )
        ):
            continue

        if correct not in ("A", "B", "C", "D"):
            continue

        cleaned_questions.append({

            "question": str(question["question"]),

            "options": {
                "A": str(options["A"]),
                "B": str(options["B"]),
                "C": str(options["C"]),
                "D": str(options["D"])
            },

            "correct_answer": correct,

            "explanation": str(
                question.get("explanation", "")
            )
        })

    if not cleaned_questions:
        raise ValueError(
            "The AI returned quiz data in an unexpected format."
        )

    return {
        "questions": cleaned_questions
    }


# =========================================================
# 9. QUIZ EVALUATION
# =========================================================

def evaluate_quiz(questions, student_answers):

    total = len(questions)
    correct_count = 0
    results = []

    for index, question in enumerate(questions):

        student_answer = str(
            student_answers.get(str(index), "")
        ).strip().upper()

        correct_answer = str(
            question.get("correct_answer", "")
        ).strip().upper()

        is_correct = (
            student_answer == correct_answer
        )

        if is_correct:
            correct_count += 1

        results.append({

            "question": question["question"],

            "student_answer": (
                student_answer or "Not answered"
            ),

            "correct_answer": correct_answer,

            "is_correct": is_correct,

            "explanation": question.get(
                "explanation",
                ""
            )
        })

    percentage = (
        round((correct_count / total) * 100, 2)
        if total else 0
    )

    return {
        "total_questions": total,
        "correct_answers": correct_count,
        "incorrect_answers": total - correct_count,
        "score": correct_count,
        "percentage": percentage,
        "results": results
    }


# =========================================================
# 10. PDF SUMMARY - TEXT CLEANING
# =========================================================

def _clean_pdf_text(text):
    """
    Clean common PDF extraction artifacts.
    Preserve meaningful line breaks.
    """

    text = html.unescape(str(text or ""))

    text = text.replace("\xa0", " ")
    text = text.replace("\u200b", "")
    text = text.replace("\ufeff", "")
    text = text.replace("\\*", "*")

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")
    text = text.replace("\x0c", "\n")

    # Join words split by hyphens at line endings.
    text = re.sub(
        r"([A-Za-z])-\s*\n\s*([a-z])",
        r"\1\2",
        text
    )

    # Remove trailing spaces from each line.
    lines = [
        line.strip()
        for line in text.splitlines()
    ]

    text = "\n".join(lines)

    # Limit excessive blank lines.
    text = re.sub(
        r"\n{3,}",
        "\n\n",
        text
    )

    return text.strip()


# =========================================================
# 11. REMOVE PAGE NUMBER ARTIFACTS
# =========================================================

def _remove_page_artifacts(text):
    """
    Remove obvious standalone page numbers.
    Avoid deleting normal numbered content.
    """

    lines = text.splitlines()
    cleaned_lines = []

    for line in lines:

        stripped = line.strip()

        if not stripped:
            cleaned_lines.append("")
            continue

        # Remove standalone page numbers.
        if re.fullmatch(
            r"(?:page\s*)?\d{1,4}",
            stripped,
            flags=re.IGNORECASE
        ):
            continue

        cleaned_lines.append(stripped)

    return "\n".join(cleaned_lines).strip()


# =========================================================
# 12. HEADING DETECTION
# =========================================================

def _is_heading(line):

    line = line.strip()

    if not line or len(line) > 110:
        return False

    # Example: 3.2 COMPUTER SOFTWARE
    if re.match(
        r"^\d+(?:\.\d+)*\.?\s+[A-Z]",
        line
    ):
        return True

    # Example: CHAPTER 3
    if re.match(
        r"^(chapter|unit|module)\s+[\wIVX-]+",
        line,
        flags=re.IGNORECASE
    ):
        return True

    # Short headings written in uppercase.
    letters = re.sub(
        r"[^A-Za-z]",
        "",
        line
    )

    if (
        len(letters) >= 4
        and len(line.split()) <= 12
        and letters.isupper()
    ):
        return True

    return False


def _heading_level(line):

    match = re.match(
        r"^(\d+(?:\.\d+)*)",
        line.strip()
    )

    if match:

        depth = match.group(1).count(".") + 1

        return min(depth + 1, 4)

    if re.match(
        r"^(chapter|unit|module)\b",
        line.strip(),
        flags=re.IGNORECASE
    ):
        return 2

    return 3


# =========================================================
# 13. RECONSTRUCT PARAGRAPHS AND SENTENCES
# =========================================================

def _split_into_sentences(text):
    """
    Join wrapped PDF lines into paragraphs before splitting
    sentences. This avoids treating every printed PDF line
    as a separate sentence.
    """

    text = _clean_pdf_text(text)

    if not text:
        return []

    lines = text.splitlines()

    paragraphs = []
    paragraph_buffer = []

    def flush_paragraph():

        if paragraph_buffer:

            paragraph = " ".join(
                part.strip()
                for part in paragraph_buffer
                if part.strip()
            )

            if paragraph:
                paragraphs.append(paragraph)

            paragraph_buffer.clear()

    for line in lines:

        line = line.strip()

        if not line:

            flush_paragraph()
            continue

        # Keep headings separate.
        if _is_heading(line):

            flush_paragraph()
            paragraphs.append(line)
            continue

        # Keep bullet and numbered list items separate.
        if re.match(
            r"^(?:[-*•●▪◦]|\d+[.)])\s+",
            line
        ):

            flush_paragraph()
            paragraphs.append(line)
            continue

        paragraph_buffer.append(line)

    flush_paragraph()

    sentences = []

    for paragraph in paragraphs:

        if (
            _is_heading(paragraph)
            or re.match(
                r"^(?:[-*•●▪◦]|\d+[.)])\s+",
                paragraph
            )
        ):

            sentences.append(paragraph)
            continue

        parts = re.split(
            r'(?<=[.!?])\s+(?=[A-Z0-9"\'])',
            paragraph
        )

        for sentence in parts:

            sentence = sentence.strip()

            if len(sentence.split()) < 4:
                continue

            if not re.search(r"[A-Za-z]", sentence):
                continue

            sentences.append(sentence)

    return sentences


def _tokenize_sentence(sentence):

    return re.findall(
        r"\b[a-zA-Z][a-zA-Z0-9'-]*\b",
        sentence.lower()
    )


# =========================================================
# 14. EXTRACTIVE SUMMARIZATION
# =========================================================

def _extractive_summary(text, summary_ratio=0.22):
    """
    Select important sentences using word frequency.
    No Groq or Gemini text-generation API is used.
    """

    sentences = _split_into_sentences(text)

    if not sentences:
        return text.strip()

    if len(sentences) <= 3:
        return "\n\n".join(sentences)

    stop_words = {
        "a", "an", "the", "and", "or", "but", "if",
        "is", "are", "was", "were", "be", "been",
        "being", "to", "of", "in", "on", "at", "by",
        "for", "from", "with", "as", "into", "about",
        "between", "through", "during", "before",
        "after", "above", "below", "up", "down",
        "out", "off", "over", "under", "again",
        "further", "then", "once", "here", "there",
        "when", "where", "why", "how", "all", "any",
        "both", "each", "few", "more", "most", "other",
        "some", "such", "no", "nor", "not", "only",
        "own", "same", "so", "than", "too", "very",
        "can", "will", "just", "should", "now",
        "this", "that", "these", "those", "it",
        "its", "he", "she", "they", "them", "their",
        "we", "our", "you", "your", "i", "me",
        "my", "his", "her", "who", "which", "what",
        "do", "does", "did", "doing", "have", "has",
        "had", "having", "may", "might", "must",
        "would", "could", "also", "etc"
    }

    sentence_words = []
    all_words = []

    for sentence in sentences:

        words = [
            word
            for word in _tokenize_sentence(sentence)
            if word not in stop_words and len(word) > 2
        ]

        sentence_words.append(words)

        if not _is_heading(sentence):
            all_words.extend(words)

    if not all_words:
        return "\n\n".join(sentences)

    word_frequency = Counter(all_words)

    max_frequency = max(word_frequency.values())

    for word in word_frequency:
        word_frequency[word] /= max_frequency

    scored_sentences = []

    for index, sentence in enumerate(sentences):

        words = sentence_words[index]

        if _is_heading(sentence):
            score = 0.0

        elif words:

            score = sum(
                word_frequency[word]
                for word in words
            ) / math.sqrt(len(words))

            score *= 1.0 + (0.15 / (index + 1))

        else:
            score = 0.0

        scored_sentences.append({
            "index": index,
            "sentence": sentence,
            "score": score
        })

    target_count = max(
        3,
        math.ceil(len(sentences) * summary_ratio)
    )

    target_count = min(
        target_count,
        30,
        len(sentences)
    )

    ranked = sorted(
        scored_sentences,
        key=lambda item: item["score"],
        reverse=True
    )

    selected = ranked[:target_count]

    selected_indexes = {
        item["index"] for item in selected
    }

    # Include a heading when the following sentence is selected.
    for index, sentence in enumerate(sentences):

        if not _is_heading(sentence):
            continue

        if index + 1 in selected_indexes:
            selected_indexes.add(index)

    selected = [
        item for item in scored_sentences
        if item["index"] in selected_indexes
    ]

    selected.sort(
        key=lambda item: item["index"]
    )

    return "\n\n".join(
        item["sentence"] for item in selected
    )


# =========================================================
# 15. FORMAT JAVA CODE
# =========================================================

def _format_java_code(code):
    """
    Reconstruct basic Java code formatting.
    This is a heuristic formatter, not a complete Java parser.
    """

    code = code.strip()

    if not code:
        return ""

    code = re.sub(
        r"\s*\{\s*",
        " {\n",
        code
    )

    code = re.sub(
        r"\s*}\s*",
        "\n}\n",
        code
    )

    code = re.sub(
        r";\s*",
        ";\n",
        code
    )

    code = re.sub(
        r"\n{2,}",
        "\n",
        code
    )

    lines = code.splitlines()

    formatted = []
    indentation = 0

    for line in lines:

        line = line.strip()

        if not line:
            continue

        if line.startswith("}"):
            indentation = max(0, indentation - 1)

        formatted.append(
            ("    " * indentation) + line
        )

        if line.endswith("{"):
            indentation += 1

    return "\n".join(formatted)


# =========================================================
# 16. EXTRACT PROGRAMMING EXAMPLES
# =========================================================

def _extract_programming_examples(text):
    """
    Detect examples containing Logic, Code and Output labels.
    """

    pattern = re.compile(
        r"Logic\s*:-?\s*(.*?)"
        r"\s*Code\s*:-?\s*(.*?)"
        r"\s*Output\s*:-?\s*(.*?)"
        r"(?=Logic\s*:-?|$)",
        flags=re.IGNORECASE | re.DOTALL
    )

    examples = []

    def replace_example(match):

        logic = match.group(1).strip()
        code = match.group(2).strip()
        output = match.group(3).strip()

        parts = []

        if logic:

            steps = re.split(
                r"[;\n]+",
                logic
            )

            steps = [
                step.strip()
                for step in steps
                if step.strip()
            ]

            if steps:

                parts.append("### Logic")

                parts.extend(
                    f"{index}. {step}"
                    for index, step in enumerate(steps, 1)
                )

        if code:

            formatted_code = _format_java_code(code)

            parts.extend([
                "### Code",
                "",
                "```java",
                formatted_code,
                "```"
            ])

        if output:

            parts.extend([
                "### Output",
                "",
                output
            ])

        examples.append("\n".join(parts))

        return "\n"

    remaining_text = pattern.sub(
        replace_example,
        text
    )

    return remaining_text, examples


# =========================================================
# 17. FORMAT THEORY NOTES
# =========================================================

def _format_study_notes(text):
    """
    Convert study material into structured Markdown.
    """

    text = _clean_pdf_text(text)

    if not text:
        return ""

    lines = text.splitlines()

    formatted = []
    paragraph_buffer = []

    def flush_paragraph():

        if paragraph_buffer:

            paragraph = " ".join(
                part.strip()
                for part in paragraph_buffer
                if part.strip()
            )

            if paragraph:
                formatted.append(paragraph)

            paragraph_buffer.clear()

    for original_line in lines:

        line = original_line.strip()

        if not line:

            flush_paragraph()

            if formatted and formatted[-1] != "":
                formatted.append("")

            continue

        # Headings.
        if _is_heading(line):

            flush_paragraph()

            level = _heading_level(line)

            formatted.append(
                "#" * level + " " + line
            )

            formatted.append("")
            continue

        # Bullet lists.
        bullet_match = re.match(
            r"^(?:[•●▪◦*–-])\s*(.+)$",
            line
        )

        if bullet_match:

            flush_paragraph()

            formatted.append(
                "- " + bullet_match.group(1).strip()
            )

            continue

        # Numbered lists.
        number_match = re.match(
            r"^(\d+)[.)]\s+(.+)$",
            line
        )

        if number_match:

            flush_paragraph()

            formatted.append(
                f"{number_match.group(1)}. "
                f"{number_match.group(2).strip()}"
            )

            continue

        # Roman-numbered lists.
        roman_match = re.match(
            r"^([ivxlcdm]+)[.)]\s+(.+)$",
            line,
            flags=re.IGNORECASE
        )

        if roman_match:

            flush_paragraph()

            formatted.append(
                "- " + roman_match.group(2).strip()
            )

            continue

        paragraph_buffer.append(line)

    flush_paragraph()

    result = "\n".join(formatted)

    result = re.sub(
        r"\n{3,}",
        "\n\n",
        result
    )

    return result.strip()


# =========================================================
# 18. RECONSTRUCT ORIGINAL DOCUMENT FROM CHUNKS
# =========================================================

def _reconstruct_document_text(chunks):
    """
    Reconstruct document text from overlapping chunks.

    IMPORTANT:
    Do not add artificial blank lines between chunks.
    The chunks already contain the original text spacing.
    """

    combined_parts = []
    previous_words = []

    for chunk in chunks:

        chunk_text = _clean_pdf_text(
            chunk.get("text", "")
        )

        if not chunk_text:
            continue

        matches = list(
            re.finditer(r"\S+", chunk_text)
        )

        current_words = [
            match.group()
            for match in matches
        ]

        overlap_found = 0

        max_overlap = min(
            len(previous_words),
            len(current_words),
            30
        )

        for size in range(max_overlap, 0, -1):

            if previous_words[-size:] == current_words[:size]:
                overlap_found = size
                break

        if overlap_found:

            remaining_text = chunk_text[
                matches[overlap_found - 1].end():
            ]

        else:

            remaining_text = chunk_text

        if remaining_text:
            combined_parts.append(remaining_text)

        previous_words = current_words

    # Join exact remaining portions without artificial separators.
    return "".join(combined_parts).strip()


# =========================================================
# 19. MAIN PDF SUMMARY FUNCTION
# =========================================================

def generate_summary(chunks):
    """
    Generate structured PDF study notes using Python.

    Supports:
    - Theory PDFs
    - Textbook chapters
    - Headings and subheadings
    - Paragraphs
    - Bullet and numbered lists
    - Programming examples
    - Logic, Code and Output sections

    No Groq or Gemini text-generation API is used.
    """

    if not chunks:
        raise ValueError(
            "No PDF content is available to summarize."
        )

    # Step 1: Reconstruct document text.
    combined_text = _reconstruct_document_text(chunks)

    if not combined_text:
        raise ValueError(
            "The uploaded PDF does not contain readable text."
        )

    # Step 2: Clean extracted PDF text.
    combined_text = _clean_pdf_text(combined_text)

    # Step 3: Remove obvious page-number artifacts.
    combined_text = _remove_page_artifacts(combined_text)

    # Step 4: Extract programming examples.
    normal_text, programming_examples = (
        _extract_programming_examples(combined_text)
    )

    # Step 5: Select important sentences.
    normal_summary = _extractive_summary(
        normal_text,
        summary_ratio=0.22
    )

    # Step 6: Format theory notes.
    formatted_summary = _format_study_notes(
        normal_summary
    )

    result_parts = []

    if formatted_summary:

        result_parts.append(
            "# Study Notes\n\n" + formatted_summary
        )

    # Step 7: Add programming examples.
    if programming_examples:

        result_parts.append(
            "# Programming Examples\n\n"
            + "\n\n---\n\n".join(programming_examples)
        )

    summary = "\n\n".join(result_parts).strip()

    if not summary:
        raise RuntimeError(
            "Python could not generate a summary from this PDF."
        )

    return summary


# =========================================================
# 20. CHAT WITH PDF
# =========================================================

def chat_with_pdf(
    question,
    relevant_chunks,
    chat_history
):

    context = "\n\n".join(
        chunk["text"] for chunk in relevant_chunks
    )

    history_text = "\n".join(
        f'{message["role"]}: {message["content"]}'
        for message in chat_history[-8:]
    )

    if context:

        pdf_instruction = (
            "Use the PDF context when relevant. "
            "If the requested information is not in the PDF, "
            "say so clearly before giving any general explanation."
        )

    else:

        pdf_instruction = (
            'No relevant PDF passage was found. Begin by saying: '
            '"This information is not available in your uploaded PDF." '
            "Then provide a separate general explanation if useful."
        )

    prompt = f"""
You are an intelligent AI Study Assistant.

Explain concepts in simple language and give examples when helpful.
Understand follow-up questions using the conversation history.
Avoid repeating explanations unnecessarily.

{pdf_instruction}

RELEVANT PDF CONTEXT:
{context if context else "No relevant context found."}

PREVIOUS CONVERSATION:
{history_text if history_text else "No previous messages."}

STUDENT'S CURRENT QUESTION:
{question}

ANSWER:
"""

    return generate_text(
        prompt,
        temperature=0.3,
        provider="groq",
        max_output_tokens=2048,
        fallback_to_gemini=True
    )
