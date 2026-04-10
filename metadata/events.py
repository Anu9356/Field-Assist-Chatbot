import json
from typing import Any, Dict
from .db import _conn

def event_already_done(event_id: str) -> bool:
    """Return True if the event is already marked done."""
    q = "SELECT status FROM ingestion_events WHERE event_id=%s LIMIT 1;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (event_id,))
            row = cur.fetchone()
            if not row: return False
            return (row[0] or "").lower() == "done"

def mark_event_processing(event_id: str, bucket: str, object_key: str, etag: str) -> None:
    """Mark an ingestion event as processing (insert or update)."""
    q = """
    INSERT INTO ingestion_events (event_id, bucket, object_key, etag, status, updated_at)
    VALUES (%s, %s, %s, %s, 'processing', NOW())
    ON CONFLICT (event_id) DO UPDATE SET
        bucket=EXCLUDED.bucket, object_key=EXCLUDED.object_key,
        etag=EXCLUDED.etag, status='processing', error=NULL, updated_at=NOW();
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (event_id, bucket, object_key, etag))

def mark_event_done(event_id: str) -> None:
    """Mark an ingestion event as done."""
    q = "UPDATE ingestion_events SET status='done', error=NULL, updated_at=NOW() WHERE event_id=%s;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (event_id,))

def mark_event_failed(event_id: str, error: str) -> None:
    """Mark an ingestion event as failed with error message."""
    q = "UPDATE ingestion_events SET status='failed', error=%s, updated_at=NOW() WHERE event_id=%s;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (error, event_id))

def write_dead_letter(event_id: str, bucket: str, object_key: str, etag: str, error: str, payload: Dict[str, Any]) -> None:
    """Persist a dead-letter record for a failed ingestion event."""
    q1 = "UPDATE ingestion_events SET status='dead_lettered', error=%s, payload_json=%s, updated_at=NOW() WHERE event_id=%s;"
    q2 = "INSERT INTO ingestion_dead_letter (event_id, bucket, object_key, etag, error, payload_json) VALUES (%s, %s, %s, %s, %s, %s);"
    payload_json = json.dumps(payload, ensure_ascii=False)
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q1, (error, payload_json, event_id))
            cur.execute(q2, (event_id, bucket, object_key, etag, error, payload_json))

def cleanup_old_events(days: int = 30) -> int:
    """Delete ingestion events older than the given number of days."""
    q = "DELETE FROM ingestion_events WHERE created_at < NOW() - (%s || ' days')::interval;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (str(days),))
            return cur.rowcount
