import requests

url = "http://localhost:11434/api/generate"

data = {
    "model": "qwen2.5:1.5b",
    "prompt": "Explain artificial intelligence in simple words.",
    "stream": False
}

response = requests.post(url, json=data)

result = response.json()

print(result["response"])