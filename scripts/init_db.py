from sqlalchemy import create_engine, text
from config import POSTGRES_URL

engine = create_engine(POSTGRES_URL)

with engine.begin() as conn:
    conn.execute(text("""
        DROP TABLE IF EXISTS document_metadata;
        CREATE TABLE document_metadata (
            id SERIAL PRIMARY KEY,
            document_name TEXT,
            bucket TEXT,
            object_key TEXT,
            page_number INT,
            chunk_id INT,
            confidence_score FLOAT,
            content TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """))

print("Metadata table created")
