from fastapi import APIRouter, Query, Depends, HTTPException
from historical_jobs.models import HistoricalJobBatch
from historical_jobs.ingestion_pipeline import ingest_historical_jobs
from job_history.job_search import search_job_history

from job_history.llm_query_parser import extract_filters_with_llm
from auth.dependencies import get_current_user
from metadata.db import _conn

router = APIRouter()


@router.post("/historical-jobs/ingest")
def ingest_jobs(data: HistoricalJobBatch):

    result = ingest_historical_jobs(data.jobs)

    return result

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
