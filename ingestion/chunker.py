from sentence_transformers import SentenceTransformer
from config import EMBEDDING_MODEL

model = SentenceTransformer(EMBEDDING_MODEL)
tokenizer = model.tokenizer

def chunk_text(pages, chunk_size_tokens=300, overlap_tokens=200):
    chunks = []

    for page in pages:
        text = page["text"]
        page_no = page["page"]

        if not text.strip():
            continue

        tokens = tokenizer.encode(text, add_special_tokens=False)
        start = 0
        chunk_id = 0

        while start < len(tokens):
            end = start + chunk_size_tokens
            chunk_tokens = tokens[start:end]
            chunk_text = tokenizer.decode(chunk_tokens)

            chunks.append({
                "text": chunk_text,
                "page": page_no,
                "chunk_id": chunk_id
            })

            chunk_id += 1
            start = max(end - overlap_tokens, end)

    return chunks
