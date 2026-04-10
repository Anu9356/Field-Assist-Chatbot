import uuid
from typing import Any, Dict, List, Optional
from psycopg2.extras import RealDictCursor
from .db import _conn


def _owner_clause(user_id: Optional[int], guest_id: Optional[str], table_alias: str) -> (str, List[Any]):
    """Return SQL ownership clause and parameters for user/guest scoping."""
    if user_id is not None:
        return f"{table_alias}.user_id = %s", [user_id]
    return f"{table_alias}.guest_id = %s", [guest_id]


def create_bookmark(
    session_id: str,
    message_id: str,
    user_id: Optional[int] = None,
    guest_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a bookmark for a specific assistant message."""
    owner_clause, owner_params = _owner_clause(user_id, guest_id, "s")

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Validate message ownership + role
            cur.execute(
                f"""
                SELECT m.id, m.role, m.content, m.created_at, s.title
                FROM chat_messages m
                JOIN chat_sessions s ON s.id = m.session_id
                WHERE m.id = %s AND m.session_id = %s AND {owner_clause};
                """,
                [message_id, session_id] + owner_params,
            )
            msg = cur.fetchone()
            if not msg:
                raise ValueError("Message not found for this session/user.")
            if msg.get("role") != "assistant":
                raise ValueError("Only assistant answers can be bookmarked.")

            # Avoid duplicates
            owner_clause_b, owner_params_b = _owner_clause(user_id, guest_id, "b")
            cur.execute(
                f"""
                SELECT id, created_at
                FROM bookmarks b
                WHERE b.message_id = %s AND {owner_clause_b};
                """,
                [message_id] + owner_params_b,
            )
            existing = cur.fetchone()
            if existing:
                return {
                    "bookmark_id": existing["id"],
                    "created_at": existing["created_at"],
                    "message": msg,
                }

            bookmark_id = str(uuid.uuid4())
            cur.execute(
                """
                INSERT INTO bookmarks (id, session_id, message_id, user_id, guest_id)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING created_at;
                """,
                (bookmark_id, session_id, message_id, user_id, guest_id),
            )
            created = cur.fetchone()
            return {
                "bookmark_id": bookmark_id,
                "created_at": created["created_at"] if created else None,
                "message": msg,
            }


def list_bookmarks(
    user_id: Optional[int] = None,
    guest_id: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """List bookmarks for a user/guest with pagination."""
    owner_clause, owner_params = _owner_clause(user_id, guest_id, "b")
    sql = f"""
    SELECT
        b.id AS bookmark_id,
        b.created_at AS bookmarked_at,
        m.id AS message_id,
        m.content,
        m.created_at AS message_created_at,
        s.id AS session_id,
        s.title AS session_title
    FROM bookmarks b
    JOIN chat_messages m ON m.id = b.message_id
    JOIN chat_sessions s ON s.id = b.session_id
    WHERE {owner_clause}
    ORDER BY b.created_at DESC
    LIMIT %s OFFSET %s;
    """
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, owner_params + [int(limit), int(offset)])
            return cur.fetchall() or []


def delete_bookmark(
    bookmark_id: str,
    user_id: Optional[int] = None,
    guest_id: Optional[str] = None,
) -> int:
    """Delete a bookmark by id for a user/guest."""
    owner_clause, owner_params = _owner_clause(user_id, guest_id, "b")
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"DELETE FROM bookmarks b WHERE b.id = %s AND {owner_clause};",
                [bookmark_id] + owner_params,
            )
            return cur.rowcount
