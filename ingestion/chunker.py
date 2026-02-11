from typing import List, Dict
import nltk


def split_document(text: str, max_words: int = 200) -> List[str]:
    """
    Split a page/text into smaller chunks for embedding.
    Uses simple word-based chunking.
    """
    if not text or not text.strip():
        return []

    words = text.split()
    chunks = []

    for i in range(0, len(words), max_words):
        chunk_words = words[i:i + max_words]
        chunks.append(" ".join(chunk_words))

    return chunks


def chunk_text(pages: List[Dict], max_words: int = 200) -> List[Dict]:
    """
    Convert raw page dicts into chunk dicts with text and metadata.
    Each chunk gets a chunk_id and page reference.
    """
    chunks = []
    for page in pages:
        text = page.get("text", "")
        page_num = page.get("page", 1)
        for idx, chunk in enumerate(split_document(text, max_words)):
            chunks.append({
                "text": chunk,
                "page": page_num,
                "chunk_id": f"{page_num}-{idx+1}",
                "start_line": 1,  # placeholder, can be refined
            })
    return chunks
