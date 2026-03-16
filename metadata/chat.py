import uuid
from datetime import datetime, timedelta
from psycopg2.extras import RealDictCursor
from .db import _conn

def create_chat_session(title="New Chat", user_id=None, guest_id=None):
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
    q = "SELECT id, role, content, created_at FROM chat_messages WHERE session_id = %s ORDER BY created_at ASC;"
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

def create_chat_session(title="New Chat", user_id=None, guest_id=None):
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

def list_user_sessions(user_id: str):
    q = """
    SELECT id, title, updated_at
    FROM chat_sessions
    WHERE user_id = %s
    ORDER BY updated_at DESC;
    """

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (user_id,))
            return cur.fetchall() or []

def list_guest_sessions(guest_id: str):
    q = """
    SELECT id, title, updated_at
    FROM chat_sessions
    WHERE guest_id = %s
    ORDER BY updated_at DESC;
    """

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (guest_id,))
            return cur.fetchall() or []

def attach_guest_sessions_to_user(guest_id: str, user_id: str):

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
    if user_id is not None:
        return f"{table_alias}.user_id = %s", [user_id]
    return f"{table_alias}.guest_id = %s", [guest_id]


def delete_chat_session(session_id: str, user_id=None, guest_id=None) -> int:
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
