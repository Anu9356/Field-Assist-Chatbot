import uuid
from datetime import datetime, timedelta
from psycopg2.extras import RealDictCursor
from .db import _conn

def create_chat_session(user_id: str = None, title: str = "New Chat") -> str:
    session_id = str(uuid.uuid4())
    q = "INSERT INTO chat_sessions (id, user_id, title) VALUES (%s, %s, %s);"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (session_id, user_id, title))
    return session_id

def insert_chat_message(session_id: str, role: str, content: str) -> None:
    q = "INSERT INTO chat_messages (id, session_id, role, content) VALUES (%s, %s, %s, %s);"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (str(uuid.uuid4()), session_id, role, content))
            cur.execute("UPDATE chat_sessions SET updated_at = NOW() WHERE id = %s;", (session_id,))
            # cur.execute(
    # "UPDATE chat_sessions SET expires_at = NOW() + INTERVAL '30 days' WHERE id = %s;",
    

def get_last_messages(session_id: str, limit: int = 20):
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

def list_active_sessions(user_id: str = None):
    if user_id:
        q = """
        SELECT id, title, updated_at FROM chat_sessions
        WHERE user_id = %s 
        ORDER BY updated_at DESC;
        """
        params = (user_id,)
    else:
        q = "SELECT id, title, updated_at FROM chat_sessions ORDER BY updated_at DESC;"
        params = ()

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, params)
            return cur.fetchall() or []
        
def get_session_summary(session_id: str):
    q = "SELECT summary FROM chat_sessions WHERE id = %s;"
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (session_id,))
            row = cur.fetchone()
            return row["summary"] if row and row["summary"] else None

def update_session_summary(session_id: str, summary: str):
    q = """
    UPDATE chat_sessions
    SET summary = %s,
        updated_at = NOW()
    WHERE id = %s;
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (summary, session_id))


def update_session_context(session_id: str, context: str):
    """
    Always writes the current raw conversation context
    (messages as text) to the context column.
    This is separate from summary which is LLM-generated.
    """
    q = """
    UPDATE chat_sessions
    SET context = %s,
        updated_at = NOW()
    WHERE id = %s;
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (context, session_id))

def get_session_context(session_id: str) -> dict:
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, user_id, title, summary, context, created_at, updated_at
                FROM chat_sessions
                WHERE id = %s
                """,
                (session_id,)
            )
            session = cur.fetchone()
            if not session:
                return None

            cur.execute(
                """
                SELECT role, content, created_at
                FROM chat_messages
                WHERE session_id = %s
                ORDER BY created_at DESC
                LIMIT 20
                """,
                (session_id,)
            )
            rows = cur.fetchall()
            messages = [
                {
                    "role":       r[0],
                    "content":    r[1],
                    "created_at": r[2].isoformat() if r[2] else None,
                }
                for r in reversed(rows)
            ]

            return {
                "session_id": str(session[0]),
                "user_id":    session[1],
                "title":      session[2],
                "summary":    session[3],   # LLM summary (after token limit)
                "context":    session[4],   # always-updated raw context
                "created_at": session[5].isoformat() if session[5] else None,
                "updated_at": session[6].isoformat() if session[6] else None,
                "messages":   messages,
            }
        
def delete_chat_session(session_id: str) -> bool:
    """
    Deletes a session and all its messages by session_id.
    Returns True if session was found and deleted, False if not found.
    CASCADE on chat_messages ensures messages are deleted automatically.
    """
    q = "DELETE FROM chat_sessions WHERE id = %s;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (session_id,))
            return cur.rowcount > 0 