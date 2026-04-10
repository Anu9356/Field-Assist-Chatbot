import uuid
import json
from datetime import datetime, timedelta
from psycopg2.extras import RealDictCursor
from .db import _conn

def create_chat_session(*, title="New Chat", user_id=None, guest_id=None):
    """Create a new chat session row and return its id."""
    session_id = str(uuid.uuid4())
    expires_at = datetime.utcnow() + timedelta(days=7)
    q = """
    INSERT INTO chat_sessions (id, title, user_id, guest_id, expires_at)
    VALUES (%s, %s, %s, %s, %s);
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (session_id, title, user_id, guest_id, expires_at))
    return session_id

def insert_chat_message(session_id: str, role: str, content) -> None:  # removed :str type hint
    """Insert a chat message; dict content is stored as JSON."""
    # Serialize full result dict to JSON string, plain text stored as-is
    content_to_store = json.dumps(content) if isinstance(content, dict) else content

    q = "INSERT INTO chat_messages (id, session_id, role, content) VALUES (%s, %s, %s, %s);"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (str(uuid.uuid4()), session_id, role, content_to_store))
            cur.execute("UPDATE chat_sessions SET updated_at = NOW() WHERE id = %s;", (session_id,))
            # cur.execute(
    # "UPDATE chat_sessions SET expires_at = NOW() + INTERVAL '30 days' WHERE id = %s;",
    

def get_last_messages(session_id: str, limit: int = 20):
    """Return the most recent chat messages for a session."""
    q = "SELECT role, content FROM chat_messages WHERE session_id = %s ORDER BY created_at DESC LIMIT %s;"
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (session_id, limit))
            rows = cur.fetchall() or []
    return list(reversed(rows))

def get_full_chat_history(session_id: str):
    """Return full chat history for a session ordered by time."""
    q = "SELECT id, role, content, created_at FROM chat_messages WHERE session_id = %s ORDER BY created_at ASC;"
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (session_id,))
            return cur.fetchall() or []

def list_active_sessions(user_id: str = None):
    """List active sessions for a user or all sessions if no user_id."""
    if user_id:
        q = """
        SELECT id, title, updated_at, status, work_order_id FROM chat_sessions
        WHERE user_id::text = %s 
        ORDER BY updated_at DESC;
        """
        params = (str(user_id),)
    else:
        q = "SELECT id, title, updated_at, status, work_order_id FROM chat_sessions ORDER BY updated_at DESC;"
        params = ()

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, params)
            return cur.fetchall() or []

def list_user_sessions(user_id: str):
    """List chat sessions for a specific user id."""
    q = """
    SELECT id, title, updated_at, status, work_order_id
    FROM chat_sessions
    WHERE user_id::text = %s
    ORDER BY updated_at DESC;
    """

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (str(user_id),))
            return cur.fetchall() or []

def list_guest_sessions(guest_id: str):
    """List chat sessions for a guest id."""
    q = """
    SELECT id, title, updated_at, status, work_order_id
    FROM chat_sessions
    WHERE guest_id = %s
    ORDER BY updated_at DESC;
    """

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (guest_id,))
            return cur.fetchall() or []

def attach_guest_sessions_to_user(guest_id: str, user_id: str):
    """Attach guest sessions to a user after signup/login."""

    q = """
    UPDATE chat_sessions
    SET user_id = %s,
        guest_id = NULL
    WHERE guest_id = %s;
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (user_id, guest_id))


def _session_owner_clause(user_id=None, guest_id=None, table_alias="s"):
    """Build ownership filter SQL for user or guest sessions."""
    if user_id is not None:
        return f"{table_alias}.user_id::text = %s", [str(user_id)]
    return f"{table_alias}.guest_id = %s", [guest_id]


def delete_chat_session(session_id: str, user_id=None, guest_id=None) -> int:
    """Delete a chat session if owned by the user/guest."""
    owner_clause, owner_params = _session_owner_clause(user_id, guest_id, "s")
    q = f"DELETE FROM chat_sessions s WHERE s.id = %s AND {owner_clause};"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, [session_id] + owner_params)
            return cur.rowcount


def update_chat_title(
    session_id: str,
    title: str,
    user_id=None,
    guest_id=None,
    only_if_default: bool = False,
) -> int:
    """Update a chat session title with optional default-only behavior."""
    owner_clause, owner_params = _session_owner_clause(user_id, guest_id, "s")
    extra = ""
    if only_if_default:
        extra = "AND (s.title IS NULL OR s.title = '' OR s.title = 'New Chat')"
    q = f"""
    UPDATE chat_sessions s
    SET title = %s, updated_at = NOW()
    WHERE s.id = %s AND {owner_clause} {extra};
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, [title, session_id] + owner_params)
            return cur.rowcount


def search_chat_messages(
    user_id=None,
    guest_id=None,
    query: str = None,
    start_date=None,
    end_date=None,
    limit: int = 50,
    offset: int = 0,
):
    """Search chat messages with optional date range and full-text query."""
    owner_clause, owner_params = _session_owner_clause(user_id, guest_id, "s")
    where = [owner_clause]
    params = owner_params[:]

    if start_date:
        where.append("m.created_at >= %s")
        params.append(start_date)
    if end_date:
        where.append("m.created_at <= %s")
        params.append(end_date)
    if query:
        where.append("to_tsvector('english', m.content) @@ websearch_to_tsquery('english', %s)")
        params.append(query)

    where_sql = " AND ".join(where)
    sql = f"""
    SELECT
        m.id AS message_id,
        m.session_id,
        m.role,
        m.content,
        m.created_at,
        s.title AS session_title
    FROM chat_messages m
    JOIN chat_sessions s ON s.id = m.session_id
    WHERE {where_sql}
    ORDER BY m.created_at DESC
    LIMIT %s OFFSET %s;
    """
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params + [int(limit), int(offset)])
            return cur.fetchall() or []

        
def get_session_summary(session_id: str):
    """Fetch the stored LLM summary for a session."""
    q = "SELECT summary FROM chat_sessions WHERE id = %s;"
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (session_id,))
            row = cur.fetchone()
            return row["summary"] if row and row["summary"] else None

def update_session_summary(session_id: str, summary: str):
    """Update the LLM summary for a session."""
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
    """Persist the raw context string for a session."""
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
    """Return session metadata plus the most recent messages."""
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

def get_chat_session_status(session_id: str):
    """Return the status field for a chat session."""
    q = "SELECT status FROM chat_sessions WHERE id = %s;"
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (session_id,))
            row = cur.fetchone()
            return row[0] if row else None

def update_chat_session_status(session_id: str, status: str):
    """Update the status of a chat session."""
    q = """
    UPDATE chat_sessions
    SET status = %s,
        updated_at = NOW()
    WHERE id = %s;
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (status, session_id))
            return cur.rowcount
        
