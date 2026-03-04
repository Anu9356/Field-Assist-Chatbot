# metadata/postgres_client.py
import os
import re
import json
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

import psycopg2
from psycopg2 import pool as psycopg2_pool
from psycopg2.extras import RealDictCursor

import uuid
from datetime import datetime, timedelta

from api.logger import get_logger

logger = get_logger("metadata.postgres")

# --------------------------------------------------
# Connection — DSN + pooled connections
# --------------------------------------------------

def _build_dsn() -> str:
    """
    Build DSN from env.
    Priority: POSTGRES_URL > individual vars.
    """
    dsn = (os.getenv("POSTGRES_URL") or "").strip()
    if dsn:
        return dsn

    host = os.getenv("POSTGRES_HOST", "postgres")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "ragdb")
    user = os.getenv("POSTGRES_USER", "raguser")
    pwd = os.getenv("POSTGRES_PASSWORD", "ragpassword")
    return f"postgresql://{user}:{pwd}@{host}:{port}/{db}"


_DSN: str = _build_dsn()
_pool: Optional[psycopg2_pool.SimpleConnectionPool] = None


def _get_pool() -> psycopg2_pool.SimpleConnectionPool:
    global _pool
    if _pool is None:
        try:
            host_part = _DSN.split("@", 1)[-1]
        except Exception:
            host_part = "unknown"
        logger.info("Initialising Postgres connection pool", extra={"dsn_host": host_part})
        _pool = psycopg2_pool.SimpleConnectionPool(minconn=1, maxconn=10, dsn=_DSN)
    return _pool


@contextmanager
def _conn():
    """
    Context manager: checkout from pool, commit/rollback, return to pool.
    """
    pool = _get_pool()
    conn = pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


# --------------------------------------------------
# Schema Init
# --------------------------------------------------

def init_metadata_table():
    ddl_create = """
    CREATE TABLE IF NOT EXISTS chunk_metadata (
        content_hash TEXT PRIMARY KEY,
        document_id TEXT,
        document_name TEXT,
        bucket TEXT,
        object_key TEXT,
        total_pages INT,
        page_number INT,
        chunk_length_chars INT,
        domain TEXT,
        section_title TEXT,
        vector_version TEXT,
        chunk_text TEXT
    );
    """

    ddl_alter = """
    ALTER TABLE chunk_metadata
      ADD COLUMN IF NOT EXISTS document_id TEXT;

    ALTER TABLE chunk_metadata
      ADD COLUMN IF NOT EXISTS total_pages INT;

    ALTER TABLE chunk_metadata
      ADD COLUMN IF NOT EXISTS domain TEXT;
    """

    ddl_indexes = """
    CREATE INDEX IF NOT EXISTS idx_chunk_metadata_document_id
    ON chunk_metadata(document_id);

    CREATE INDEX IF NOT EXISTS idx_chunk_metadata_document_name
    ON chunk_metadata(document_name);

    CREATE INDEX IF NOT EXISTS idx_chunk_metadata_object_key
    ON chunk_metadata(object_key);

    CREATE INDEX IF NOT EXISTS idx_chunk_metadata_chunk_text_fts
    ON chunk_metadata
    USING GIN (to_tsvector('english', chunk_text));
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_create)
            cur.execute(ddl_alter)
            cur.execute(ddl_indexes)

    logger.info("chunk_metadata ensured (schema + indexes)")


def init_event_tables():
    ddl_events = """
    CREATE TABLE IF NOT EXISTS ingestion_events (
        event_id TEXT PRIMARY KEY,
        bucket TEXT,
        object_key TEXT,
        etag TEXT,
        status TEXT,
        error TEXT,
        payload_json TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW()
    );
    """

    ddl_dlq = """
    CREATE TABLE IF NOT EXISTS ingestion_dead_letter (
        id SERIAL PRIMARY KEY,
        event_id TEXT,
        bucket TEXT,
        object_key TEXT,
        etag TEXT,
        error TEXT,
        payload_json TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_events)
            cur.execute(ddl_dlq)

    logger.info("event tables ensured")


# ==============================
# EXTENDED DOCUMENT SCHEMA
# ==============================

def init_extended_schema():
    ddl_documents = """
    CREATE TABLE IF NOT EXISTS documents (
        document_id TEXT PRIMARY KEY,
        document_name TEXT,
        bucket TEXT,
        object_key TEXT,
        etag TEXT,
        domain TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW()
    );
    """

    ddl_equipment = """
    CREATE TABLE IF NOT EXISTS equipment (
        equipment_id SERIAL PRIMARY KEY,
        equipment_name TEXT UNIQUE NOT NULL,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """

    ddl_document_equipment = """
    CREATE TABLE IF NOT EXISTS document_equipment (
        document_id TEXT NOT NULL,
        equipment_id INT NOT NULL,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        PRIMARY KEY (document_id, equipment_id),
        FOREIGN KEY (document_id) REFERENCES documents(document_id) ON DELETE CASCADE,
        FOREIGN KEY (equipment_id) REFERENCES equipment(equipment_id) ON DELETE CASCADE
    );
    """

    ddl_equipment_indexes = """
    CREATE INDEX IF NOT EXISTS idx_equipment_name
        ON equipment(equipment_name);

    CREATE INDEX IF NOT EXISTS idx_document_equipment_doc
        ON document_equipment(document_id);

    CREATE INDEX IF NOT EXISTS idx_document_equipment_eq
        ON document_equipment(equipment_id);
    """

    ddl_document_relationships = """
    CREATE TABLE IF NOT EXISTS document_relationships (
        id SERIAL PRIMARY KEY,
        source_document_id TEXT NOT NULL,
        target_document_id TEXT NOT NULL,
        relationship_type TEXT NOT NULL,
        equipment_id INT NOT NULL,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        UNIQUE(source_document_id, target_document_id, relationship_type, equipment_id),
        FOREIGN KEY (source_document_id) REFERENCES documents(document_id) ON DELETE CASCADE,
        FOREIGN KEY (target_document_id) REFERENCES documents(document_id) ON DELETE CASCADE,
        FOREIGN KEY (equipment_id) REFERENCES equipment(equipment_id) ON DELETE CASCADE
    );
    """

    ddl_chat_sessions = """
    CREATE TABLE IF NOT EXISTS chat_sessions (
        id UUID PRIMARY KEY,
        title TEXT,
        summary TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW(),
        expires_at TIMESTAMPTZ
    );
    """

    ddl_chat_messages = """
    CREATE TABLE IF NOT EXISTS chat_messages (
        id UUID PRIMARY KEY,
        session_id UUID REFERENCES chat_sessions(id) ON DELETE CASCADE,
        role TEXT CHECK (role IN ('user','assistant')),
        content TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """

    ddl_chat_indexes = """
    CREATE INDEX IF NOT EXISTS idx_chat_sessions_updated
    ON chat_sessions(updated_at DESC);

    CREATE INDEX IF NOT EXISTS idx_chat_messages_session
    ON chat_messages(session_id);
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_documents)
            cur.execute(ddl_equipment)
            cur.execute(ddl_document_equipment)
            cur.execute(ddl_equipment_indexes)
            cur.execute(ddl_document_relationships)
            cur.execute(ddl_chat_sessions)
            cur.execute(ddl_chat_messages)
            cur.execute(ddl_chat_indexes)

    logger.info("extended document schema ensured")


# --------------------------------------------------
# Chunk metadata CRUD
# --------------------------------------------------

def chunk_exists(content_hash: str) -> bool:
    q = "SELECT 1 FROM chunk_metadata WHERE content_hash=%s LIMIT 1;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (content_hash,))
            return cur.fetchone() is not None


def upsert_chunk_metadata(rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return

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
    )
    ON CONFLICT (content_hash) DO UPDATE SET
        document_id = EXCLUDED.document_id,
        document_name = EXCLUDED.document_name,
        bucket = EXCLUDED.bucket,
        object_key = EXCLUDED.object_key,
        total_pages = EXCLUDED.total_pages,
        page_number = EXCLUDED.page_number,
        chunk_length_chars = EXCLUDED.chunk_length_chars,
        domain = EXCLUDED.domain,
        section_title = EXCLUDED.section_title,
        vector_version = EXCLUDED.vector_version,
        chunk_text = EXCLUDED.chunk_text;
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.executemany(q, rows)

    logger.info("chunk_metadata upserted", extra={"rows": len(rows)})


def fetch_metadata_by_hashes(content_hashes: List[str]) -> List[Dict[str, Any]]:
    if not content_hashes:
        return []

    q = """
    SELECT
        content_hash, document_id, document_name, bucket, object_key, total_pages,
        page_number, chunk_length_chars, domain, section_title, vector_version, chunk_text
    FROM chunk_metadata
    WHERE content_hash = ANY(%s);
    """

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (content_hashes,))
            return cur.fetchall() or []


def get_chunk_by_vector_id(content_hash: str) -> Optional[Dict[str, Any]]:
    q = """
    SELECT
        content_hash, document_id, document_name, bucket, object_key, total_pages,
        page_number, chunk_length_chars, domain, section_title, vector_version, chunk_text
    FROM chunk_metadata
    WHERE content_hash=%s
    LIMIT 1;
    """
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (content_hash,))
            return cur.fetchone()


def delete_document(document_name: str) -> List[str]:
    q_select = "SELECT content_hash FROM chunk_metadata WHERE document_name=%s;"
    q_delete = "DELETE FROM chunk_metadata WHERE document_name=%s;"
    hashes: List[str] = []

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q_select, (document_name,))
            rows = cur.fetchall() or []
            hashes = [r[0] for r in rows]
            cur.execute(q_delete, (document_name,))

    logger.info("Deleted document metadata", extra={"document_name": document_name, "chunks": len(hashes)})
    return hashes


def delete_by_object_key(object_key: str) -> List[str]:
    q_select = "SELECT content_hash FROM chunk_metadata WHERE object_key=%s;"
    q_delete = "DELETE FROM chunk_metadata WHERE object_key=%s;"
    hashes: List[str] = []

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q_select, (object_key,))
            rows = cur.fetchall() or []
            hashes = [r[0] for r in rows]
            cur.execute(q_delete, (object_key,))

    logger.info("Deleted document metadata by object_key", extra={"object_key": object_key, "chunks": len(hashes)})
    return hashes


# --------------------------------------------------
# Documents table helpers (used by ingestion + RAG graph)
# --------------------------------------------------

def insert_document(
    document_id: str,
    document_name: str,
    bucket: str,
    object_key: str,
    etag: str,
    domain: str
) -> None:
    q = """
    INSERT INTO documents (
        document_id, document_name, bucket, object_key, etag, domain, created_at, updated_at
    ) VALUES (
        %(document_id)s, %(document_name)s, %(bucket)s, %(object_key)s, %(etag)s, %(domain)s, NOW(), NOW()
    )
    ON CONFLICT (document_id) DO UPDATE SET
        document_name = EXCLUDED.document_name,
        bucket = EXCLUDED.bucket,
        object_key = EXCLUDED.object_key,
        etag = EXCLUDED.etag,
        domain = EXCLUDED.domain,
        updated_at = NOW();
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, {
                "document_id": document_id,
                "document_name": document_name,
                "bucket": bucket,
                "object_key": object_key,
                "etag": etag,
                "domain": domain,
            })

    logger.info("Document metadata inserted/updated", extra={"document_id": document_id})


def fetch_related_document_ids(document_ids: List[str]) -> List[str]:
    if not document_ids:
        return []

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT
                    CASE
                        WHEN source_document_id = ANY(%s)
                        THEN target_document_id
                        ELSE source_document_id
                    END AS related_document_id
                FROM document_relationships
                WHERE source_document_id = ANY(%s)
                   OR target_document_id = ANY(%s);
                """,
                (document_ids, document_ids, document_ids)
            )
            rows = cur.fetchall() or []

    out = []
    for r in rows:
        rid = r[0]
        if rid and rid not in document_ids:
            out.append(rid)
    return out


def fetch_domains_by_document_ids(document_ids: List[str]) -> Dict[str, str]:
    if not document_ids:
        return {}

    query = """
        SELECT document_id, domain
        FROM documents
        WHERE document_id = ANY(%s)
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (document_ids,))
            rows = cur.fetchall() or []

    return {row[0]: row[1] for row in rows}


# --------------------------------------------------
# Ingestion event helpers (webhook idempotency)
# --------------------------------------------------

def event_already_done(event_id: str) -> bool:
    q = "SELECT status FROM ingestion_events WHERE event_id=%s LIMIT 1;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (event_id,))
            row = cur.fetchone()
            if not row:
                return False
            status = (row[0] or "").lower()
            return status == "done"


def mark_event_processing(event_id: str, bucket: str, object_key: str, etag: str) -> None:
    q = """
    INSERT INTO ingestion_events (event_id, bucket, object_key, etag, status, updated_at)
    VALUES (%s, %s, %s, %s, 'processing', NOW())
    ON CONFLICT (event_id) DO UPDATE SET
        bucket=EXCLUDED.bucket,
        object_key=EXCLUDED.object_key,
        etag=EXCLUDED.etag,
        status='processing',
        error=NULL,
        updated_at=NOW();
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (event_id, bucket, object_key, etag))


def mark_event_done(event_id: str) -> None:
    q = "UPDATE ingestion_events SET status='done', error=NULL, updated_at=NOW() WHERE event_id=%s;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (event_id,))


def mark_event_failed(event_id: str, error: str) -> None:
    q = "UPDATE ingestion_events SET status='failed', error=%s, updated_at=NOW() WHERE event_id=%s;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (error, event_id))


def write_dead_letter(
    event_id: str,
    bucket: str,
    object_key: str,
    etag: str,
    error: str,
    payload: Dict[str, Any]
) -> None:
    q1 = """
    UPDATE ingestion_events
    SET status='dead_lettered', error=%s, payload_json=%s, updated_at=NOW()
    WHERE event_id=%s;
    """
    q2 = """
    INSERT INTO ingestion_dead_letter (event_id, bucket, object_key, etag, error, payload_json)
    VALUES (%s, %s, %s, %s, %s, %s);
    """

    payload_json = json.dumps(payload, ensure_ascii=False)

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q1, (error, payload_json, event_id))
            cur.execute(q2, (event_id, bucket, object_key, etag, error, payload_json))


def cleanup_old_events(days: int = 30) -> int:
    q = "DELETE FROM ingestion_events WHERE created_at < NOW() - (%s || ' days')::interval;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (str(days),))
            return cur.rowcount


# --------------------------------------------------
# Keyword search fallback (used by retriever hybrid fallback)
# --------------------------------------------------

def _tokenize_for_ilike(q: str) -> List[str]:
    """
    Tokenize a query into useful ILIKE tokens.
    Handles units/symbols so queries like "L/min" don't kill matching.
    """
    q = (q or "").strip().lower()
    if not q:
        return []

    # Normalize common unit patterns
    q = q.replace("l/min", "l min").replace("lpm", "lpm")
    q = q.replace("mω", "mohm").replace("mΩ", "mohm").replace("mohm", "mohm")
    q = q.replace("/", " ").replace("–", " ").replace("-", " ")

    raw = re.split(r"\s+", q)
    tokens: List[str] = []
    for t in raw:
        t = re.sub(r"[^\w.]", "", t)  # keep letters/numbers/underscore/dot
        if len(t) >= 3:
            tokens.append(t)

    # Keep the most meaningful tokens (avoid huge OR clause)
    stop = {"what", "is", "the", "of", "for", "a", "an", "to", "in", "on", "and", "at", "during"}
    tokens = [t for t in tokens if t not in stop]

    # unique + cap
    out = []
    seen = set()
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
        if len(out) >= 8:
            break

    return out


def keyword_search_chunks(
    query: str,
    limit: int = 40,
    object_key: Optional[str] = None,
    document_name: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Postgres full-text fallback (BM25-ish ranking via ts_rank_cd).
    Returns rows including chunk_text + bm25_score.
    """
    q = (query or "").strip()
    if not q:
        return []

    where = []
    params: List[Any] = []

    if object_key:
        where.append("object_key = %s")
        params.append(object_key)

    if document_name:
        where.append("document_name = %s")
        params.append(document_name)

    where.append("to_tsvector('english', chunk_text) @@ websearch_to_tsquery('english', %s)")
    params.append(q)

    where_sql = " AND ".join(where)

    sql = f"""
    SELECT
        content_hash,
        document_id,
        document_name,
        bucket,
        object_key,
        total_pages,
        page_number,
        chunk_length_chars,
        domain,
        section_title,
        vector_version,
        chunk_text,
        ts_rank_cd(
            to_tsvector('english', chunk_text),
            websearch_to_tsquery('english', %s)
        ) AS bm25_score
    FROM chunk_metadata
    WHERE {where_sql}
    ORDER BY bm25_score DESC
    LIMIT %s;
    """

    params2 = [q] + params + [int(limit)]

    try:
        with _conn() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, params2)
                rows = cur.fetchall() or []
                if rows:
                    return rows
    except Exception:
        logger.warning("Postgres FTS search failed; trying ILIKE fallback", exc_info=True)

    # -----------------------------
    # Improved ILIKE fallback (token OR)
    # -----------------------------
    tokens = _tokenize_for_ilike(q)
    if not tokens:
        tokens = [q]

    sql2_where = []
    params3: List[Any] = []

    if object_key:
        sql2_where.append("object_key = %s")
        params3.append(object_key)
    if document_name:
        sql2_where.append("document_name = %s")
        params3.append(document_name)

    # Build OR clause: (chunk_text ILIKE %tok1% OR chunk_text ILIKE %tok2% ...)
    or_clauses = []
    for t in tokens:
        or_clauses.append("chunk_text ILIKE %s")
        params3.append(f"%{t}%")

    sql2_where.append("(" + " OR ".join(or_clauses) + ")")

    where2 = " AND ".join(sql2_where)

    sql2 = f"""
    SELECT
        content_hash,
        document_id,
        document_name,
        bucket,
        object_key,
        total_pages,
        page_number,
        chunk_length_chars,
        domain,
        section_title,
        vector_version,
        chunk_text,
        0.0 AS bm25_score
    FROM chunk_metadata
    WHERE {where2}
    LIMIT %s;
    """

    params3.append(int(limit))

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql2, params3)
            return cur.fetchall() or []


# --------------------------------------------------
# Chat session + memory helpers
# --------------------------------------------------

def create_chat_session(title: str = "New Chat") -> str:
    session_id = str(uuid.uuid4())
    expires_at = datetime.utcnow() + timedelta(days=7)

    q = """
    INSERT INTO chat_sessions (id, title, expires_at)
    VALUES (%s, %s, %s);
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (session_id, title, expires_at))

    return session_id


def insert_chat_message(session_id: str, role: str, content: str) -> None:
    q = """
    INSERT INTO chat_messages (id, session_id, role, content)
    VALUES (%s, %s, %s, %s);
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (str(uuid.uuid4()), session_id, role, content))
            cur.execute(
                "UPDATE chat_sessions SET updated_at = NOW() WHERE id = %s;",
                (session_id,)
            )


def get_last_messages(session_id: str, limit: int = 6):
    q = """
    SELECT role, content
    FROM chat_messages
    WHERE session_id = %s
    ORDER BY created_at DESC
    LIMIT %s;
    """

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (session_id, limit))
            rows = cur.fetchall() or []

    return list(reversed(rows))


def get_full_chat_history(session_id: str):
    q = """
    SELECT role, content, created_at
    FROM chat_messages
    WHERE session_id = %s
    ORDER BY created_at ASC;
    """

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (session_id,))
            return cur.fetchall() or []


def list_active_sessions():
    q = """
    SELECT id, title, updated_at
    FROM chat_sessions
    WHERE expires_at > NOW()
    ORDER BY updated_at DESC;
    """

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q)
            return cur.fetchall() or []