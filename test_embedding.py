import requests

url = "http://localhost:11434/api/embeddings"

data = {
    "model": "nomic-embed-text",
    "prompt": "Management is the process of planning and organizing resources."
}

response = requests.post(url, json=data)

result = response.json()

embedding = result["embedding"]

print("Embedding generated successfully!")
print("Number of numerical values:", len(embedding))
print("First 10 values:", embedding[:10])