from rag_utils import (
    split_text,
    search_chunks,
    generate_answer
)

sample_text = """
Management is the process of planning and organizing resources.

Planning involves deciding organizational goals.
Organizing involves assigning tasks and responsibilities.

Leadership helps guide employees towards organizational goals.
Controlling ensures that activities follow the planned objectives.
"""

# Step 1: Split the text
chunks = split_text(sample_text, chunk_size=25, overlap=5)

# Step 2: Ask a question
question = "How does planning help an organisation?"

# Step 3: Find relevant information
results = search_chunks(chunks, question, top_k=2)

# Step 4: Generate an AI answer
answer = generate_answer(question, results)

print("\nStudent Question:")
print(question)

print("\nAI Study Assistant Answer:")
print(answer)