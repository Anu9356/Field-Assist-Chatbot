import uuid
from datetime import datetime
from psycopg2.extras import RealDictCursor
from .db import _conn

def create_discrepancy(
    session_id: str,
    work_order_id: str,
    technician_id: int,
    description: str,
    reality_details: str = None,
    plan_details: str = None,
    priority: str = "Normal",
    resolution_guidance: str = None
):
    """Insert a new discrepancy and return its id."""
    discrepancy_id = str(uuid.uuid4())
    q = """
    INSERT INTO field_discrepancies (
        id, session_id, work_order_id, technician_id, description, 
        reality_details, plan_details, priority, resolution_guidance
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    RETURNING id;
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (
                discrepancy_id, session_id, work_order_id, technician_id, 
                description, reality_details, plan_details, priority, resolution_guidance
            ))
            return cur.fetchone()[0]

def list_discrepancies(
    limit: int = 50,
    offset: int = 0,
    status: str = None,
    work_order_id: str = None
):
    """List discrepancies with optional status/work-order filters."""
    where = []
    params = []
    if status:
        where.append("status = %s")
        params.append(status)
    if work_order_id:
        where.append("work_order_id = %s")
        params.append(work_order_id)
    
    where_sql = ""
    if where:
        where_sql = "WHERE " + " AND ".join(where)
    
    q = f"""
    SELECT 
        d.id, d.session_id, d.work_order_id, d.technician_id, 
        u.name as technician_name,
        d.description, d.reality_details, d.plan_details, 
        d.status, d.priority, d.resolution_guidance, 
        d.created_at, d.updated_at
    FROM field_discrepancies d
    LEFT JOIN users u ON d.technician_id = u.id
    {where_sql}
    ORDER BY d.created_at DESC
    LIMIT %s OFFSET %s;
    """
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, params + [limit, offset])
            return cur.fetchall() or []

def get_discrepancy_by_id(discrepancy_id: str):
    """Fetch a discrepancy row by id."""
    q = """
    SELECT 
        d.id, d.session_id, d.work_order_id, d.technician_id, 
        u.name as technician_name,
        d.description, d.reality_details, d.plan_details, 
        d.status, d.priority, d.resolution_guidance, 
        d.created_at, d.updated_at
    FROM field_discrepancies d
    LEFT JOIN users u ON d.technician_id = u.id
    WHERE d.id = %s;
    """
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(q, (discrepancy_id,))
            return cur.fetchone()

def update_discrepancy_status(discrepancy_id: str, status: str, resolution_guidance: str = None):
    """Update discrepancy status and optional guidance."""
    q = """
    UPDATE field_discrepancies
    SET status = %s, 
        resolution_guidance = COALESCE(%s, resolution_guidance),
        updated_at = NOW()
    WHERE id = %s;
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, (status, resolution_guidance, discrepancy_id))
            return cur.rowcount
