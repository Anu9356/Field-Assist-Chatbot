from fastapi import APIRouter, Query, Depends, HTTPException,Request,Body
from historical_jobs.models import HistoricalJob
from historical_jobs.ingestion_pipeline import ingest_historical_jobs
from job_history.job_search import search_job_history

from job_history.llm_query_parser import extract_filters_with_llm
from auth.dependencies import get_current_user
from metadata.db import _conn
from datetime import datetime
router = APIRouter()



@router.post("/historical-jobs/ingest/{session_id}")
async def ingest_jobs(
    session_id: str,
    body: dict = Body(...),
    user=Depends(get_current_user),
):
    status = (body.get("work_order_status") or "").lower()
    status_map = {
        "open": "Open",
        "inprogress": "In Progress",
        "in_progress": "In Progress",
        "closed": "Completed",
        "escalated": "Escalated",
    }
    chat_status_map = {
        "open": "open",
        "inprogress": "inprogress",
        "in_progress": "inprogress",
        "closed": "completed",
        "escalated": "escalated",
    }
    normalized_status = status_map.get(status, None)
    chat_status = chat_status_map.get(status, None)
    requires_details = status in {"closed", "escalated"}

    required = ["work_order_id", "equipment_id"]
    if requires_details:
        required += [
            "model_number",
            "work_type",
            "job_date",
            "issues_encountered",
            "resolution_summary",
            "user_notes",
            "outcome",
        ]

    missing = [f for f in required if not body.get(f)]
    if missing:
        raise HTTPException(status_code=422, detail=f"Missing required fields: {missing}")

    # Parse and validate job_date
    job_date_raw = body.get("job_date") or datetime.utcnow().isoformat()
    try:
        job_date = datetime.fromisoformat(str(job_date_raw))
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid job_date format. Expected ISO 8601.")

    job = {
        "work_order_id":      body["work_order_id"],
        "equipment_id":       body["equipment_id"],
        "model_number":       body.get("model_number"),
        "work_type":          body.get("work_type"),
        "job_date":           job_date,
        "user_notes":         body.get("user_notes"),
        "issues_encountered": body.get("issues_encountered"),
        "resolution_summary": body.get("resolution_summary"),
        "outcome":            body.get("outcome"),
        "work_order_status":  normalized_status,
        "chat_status":        chat_status,
    }

    result = ingest_historical_jobs(job, session_id, user)
    return result


#n8n api
@router.get("/jobs/history")
def get_job_history(
    query: str,
    limit: int = 5,
    offset: int = 0
):
    # 🔥 LLM extraction
    filters = extract_filters_with_llm(query)

    result = search_job_history(
        query=query,
        equipment_id=filters["equipment_id"],
        model_number=filters["model_number"],
        work_type=filters["work_type"],
        limit=limit,
        offset=offset
    )

    result["applied_filters"] = filters

    return result


@router.get("/field-assist/work-orders")
def get_work_orders(
    user_id: int = Query(..., description="Technician user ID"),
    user=Depends(get_current_user),
):
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    wo.work_order_id,
                    wo.title,
                    wot.type_name AS work_type
                FROM work_orders wo
                JOIN work_order_types wot ON wo.work_type = wot.type_code
                WHERE wo.assignee_id = %s
                ORDER BY wo.scheduled_date, wo.priority DESC
            """, (user_id,))
            rows = cur.fetchall()
            cols = [desc[0] for desc in cur.description]

    if not rows:
        raise HTTPException(
            status_code=404,
            detail=f"No work orders found for user_id {user_id}"
        )

    return {
        "count": len(rows),
        "work_orders": [dict(zip(cols, row)) for row in rows]
    }


@router.get("/field-assist/equipment")
def get_equipment(
    work_order_id: str = Query(..., description="Work order ID e.g. WO2"),
    user=Depends(get_current_user),
):
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    ea.equipment_id,
                    ea.equipment_name,
                    ea.model
                FROM work_orders wo
                JOIN equipment_assets ea ON wo.equipment_id = ea.equipment_id
                WHERE wo.work_order_id = %s
            """, (work_order_id.upper(),))
            row = cur.fetchone()
            cols = [desc[0] for desc in cur.description] if cur.description else []

    if not row:
        raise HTTPException(
            status_code=404,
            detail=f"No equipment found for work_order_id {work_order_id}"
        )

    return dict(zip(cols, row))
