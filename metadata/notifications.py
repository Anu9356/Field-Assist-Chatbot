from typing import Optional, List, Dict, Any
from api.logger import get_logger
from .db import _conn

logger = get_logger("metadata.notifications")

def create_notification(message: str, discrepancy_id: Optional[str] = None, recipient_id: Optional[int] = None, recipient_role: Optional[str] = None) -> str:
    """Creates a new notification. Returns the UUID."""
    sql = """
    INSERT INTO notifications (recipient_id, recipient_role, message, discrepancy_id)
    VALUES (%s, %s, %s, %s)
    RETURNING id;
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (recipient_id, recipient_role, message, discrepancy_id))
            notif_id = cur.fetchone()[0]
        conn.commit()
    return notif_id

def list_notifications(limit: int = 50, offset: int = 0, recipient_id: Optional[int] = None, role: Optional[str] = None) -> List[Dict[str, Any]]:
    """Lists unread and recent notifications for a given user or role."""
    sql = """
    SELECT 
        n.id, n.recipient_id, n.recipient_role, n.message, n.discrepancy_id, n.is_read, n.created_at,
        d.work_order_id,
        w.equipment_id,
        u.name as technician_name,
        d.priority as discrepancy_priority,
        d.description as discrepancy_description
    FROM notifications n
    LEFT JOIN field_discrepancies d ON n.discrepancy_id = d.id
    LEFT JOIN users u ON d.technician_id = u.id
    LEFT JOIN work_orders w ON d.work_order_id = w.work_order_id
    WHERE (n.recipient_id = %s OR n.recipient_role = %s)
    ORDER BY n.is_read ASC, n.created_at DESC
    LIMIT %s OFFSET %s;
    """
    results = []
    from psycopg2.extras import RealDictCursor
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, (recipient_id, role, limit, offset))
            for r in cur.fetchall():
                results.append({
                    "id": str(r["id"]),
                    "recipient_id": r["recipient_id"],
                    "recipient_role": r["recipient_role"],
                    "message": r["message"],
                    "discrepancy_id": str(r["discrepancy_id"]) if r["discrepancy_id"] else None,
                    "is_read": r["is_read"],
                    "created_at": r["created_at"].isoformat() if r["created_at"] else None,
                    "work_order_id": r.get("work_order_id"),
                    "equipment_id": r.get("equipment_id"),
                    "technician_name": r.get("technician_name"),
                    "discrepancy_priority": r.get("discrepancy_priority"),
                    "discrepancy_description": r.get("discrepancy_description")
                })
    return results

def mark_notification_read(notification_id: str) -> bool:
    """Marks a single notification as read."""
    sql = """
    UPDATE notifications
    SET is_read = TRUE, updated_at = NOW()
    WHERE id = %s
    RETURNING id;
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (notification_id,))
            updated = cur.fetchone()
        conn.commit()
    return bool(updated)
