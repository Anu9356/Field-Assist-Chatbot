from sqlalchemy import create_engine, text
from config import POSTGRES_URL

engine = create_engine(POSTGRES_URL)

def save_chunk_metadata(chunk: dict, vector_id: int):
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO document_metadata
                (document_name, bucket, object_key, page_number, chunk_id, confidence_score, content)
                VALUES (:document, :bucket, :object_key, :page, :chunk_id, :confidence, :content)
            """),
            {
                "document": chunk["metadata"]["document"],
                "bucket": chunk["metadata"]["bucket"],
                "object_key": chunk["metadata"]["document"],
                "page": chunk["metadata"]["page"],
                "chunk_id": vector_id,
                "confidence": 1.0,
                "content": chunk["text"]
            }
        )

def get_chunk_by_chunk_id(chunk_id: int):
    with engine.connect() as conn:
        return conn.execute(
            text("""
                SELECT document_name, page_number, content
                FROM document_metadata
                WHERE chunk_id = :chunk_id
            """),
            {"chunk_id": chunk_id}
        ).fetchone()
