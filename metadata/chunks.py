from typing import Any, Dict, List, Optional
from psycopg2.extras import RealDictCursor
from api.logger import get_logger
from .db import _conn

logger = get_logger("metadata.chunks")

def chunk_exists(content_hash: str) -> bool:
    """Return True if a chunk with this hash already exists."""
    q = "SELECT 1 FROM chunk_metadata WHERE content_hash=%s LIMIT 1;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (content_hash,))
            return cur.fetchone() is not None

def upsert_chunk_metadata(rows: List[Dict[str, Any]]) -> None:
    """Upsert chunk metadata rows into Postgres."""
    if not rows: return
    for r in rows:
        r.setdefault("document_id", None)
        r.setdefault("total_pages", None)

    q = """
    INSERT INTO chunk_metadata (
        content_hash, document_id, document_name, bucket, object_key, total_pages,
        page_number, chunk_length_chars, domain, section_title, vector_version, chunk_text
    ) VALUES (
        %(content_hash)s, %(document_id)s, %(document_name)s, %(bucket)s, %(object_key)s, %(total_pages)s,
        %(page_number)s, %(chunk_length_chars)s, %(domain)s, %(section_title)s, %(vector_version)s, %(chunk_text)s
    ) ON CONFLICT (content_hash) DO UPDATE SET
        document_id = EXCLUDED.document_id, document_name = EXCLUDED.document_name,
        bucket = EXCLUDED.bucket, object_key = EXCLUDED.object_key, total_pages = EXCLUDED.total_pages,
        page_number = EXCLUDED.page_number, chunk_length_chars = EXCLUDED.chunk_length_chars,
        domain = EXCLUDED.domain, section_title = EXCLUDED.section_title,
        vector_version = EXCLUDED.vector_version, chunk_text = EXCLUDED.chunk_text;
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.executemany(q, rows)
    logger.info("chunk_metadata upserted", extra={"rows": len(rows)})

def fetch_metadata_by_hashes(content_hashes: List[str]) -> List[Dict[str, Any]]:
    """Fetch chunk metadata for a list of hashes."""
    if not content_hashes: return []
    q = "SELECT * FROM chunk_metadata WHERE content_hash = ANY(%s);"
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (content_hashes,))
            return cur.fetchall() or []

def get_chunk_by_vector_id(content_hash: str) -> Optional[Dict[str, Any]]:
    """Fetch a single chunk metadata row by content hash."""
    q = "SELECT * FROM chunk_metadata WHERE content_hash=%s LIMIT 1;"
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (content_hash,))
            return cur.fetchone()

def delete_document(document_name: str) -> List[str]:
    """Delete chunk metadata by document name and return hashes removed."""
    q_select = "SELECT content_hash FROM chunk_metadata WHERE document_name=%s;"
    q_delete = "DELETE FROM chunk_metadata WHERE document_name=%s;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q_select, (document_name,))
            hashes = [r[0] for r in (cur.fetchall() or [])]
            cur.execute(q_delete, (document_name,))
    logger.info("Deleted document metadata", extra={"document_name": document_name, "chunks": len(hashes)})
    return hashes

def delete_by_object_key(object_key: str) -> List[str]:
    """Delete chunk metadata by object key and return hashes removed."""
    q_select = "SELECT content_hash FROM chunk_metadata WHERE object_key=%s;"
    q_delete = "DELETE FROM chunk_metadata WHERE object_key=%s;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q_select, (object_key,))
            hashes = [r[0] for r in (cur.fetchall() or [])]
            cur.execute(q_delete, (object_key,))
    logger.info("Deleted document metadata by object_key", extra={"object_key": object_key, "chunks": len(hashes)})
    return hashes
