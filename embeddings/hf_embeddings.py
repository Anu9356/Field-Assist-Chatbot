from langchain_huggingface import HuggingFaceEmbeddings
from config import EMBEDDING_MODEL

embedding_model = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)

def embed_chunks(chunks):
    texts = [c["text"] for c in chunks]
    vectors = embedding_model.embed_documents(texts)

    for i, chunk in enumerate(chunks):
        chunk["vector"] = vectors[i]

    return chunks
