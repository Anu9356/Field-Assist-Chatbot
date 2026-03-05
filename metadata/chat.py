import uuid
from datetime import datetime, timedelta
from psycopg2.extras import RealDictCursor
from .db import _conn

def create_chat_session(title: str = "New Chat") -> str:
    session_id = str(uuid.uuid4())
    expires_at = datetime.utcnow() + timedelta(days=7)
    q = "INSERT INTO chat_sessions (id, title, expires_at) VALUES (%s, %s, %s);"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (session_id, title, expires_at))
    return session_id

def insert_chat_message(session_id: str, role: str, content: str) -> None:
    q = "INSERT INTO chat_messages (id, session_id, role, content) VALUES (%s, %s, %s, %s);"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (str(uuid.uuid4()), session_id, role, content))
            cur.execute("UPDATE chat_sessions SET updated_at = NOW() WHERE id = %s;", (session_id,))

def get_last_messages(session_id: str, limit: int = 6):
    q = "SELECT role, content FROM chat_messages WHERE session_id = %s ORDER BY created_at DESC LIMIT %s;"
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (session_id, limit))
            rows = cur.fetchall() or []
    return list(reversed(rows))

def get_full_chat_history(session_id: str):
    q = "SELECT role, content, created_at FROM chat_messages WHERE session_id = %s ORDER BY created_at ASC;"
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (session_id,))
            return cur.fetchall() or []

def list_active_sessions():
    q = "SELECT id, title, updated_at FROM chat_sessions WHERE expires_at > NOW() ORDER BY updated_at DESC;"
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q)
            return cur.fetchall() or []