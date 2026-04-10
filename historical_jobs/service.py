from typing import List
from psycopg2.extras import execute_values
from metadata.db import _conn


def insert_jobs_bulk(job: dict, session_id: str, user):
    """Insert a historical job and update related chat/work-order records."""
    user_id = user.get("user_id")

    insert_query = """
    INSERT INTO historical_jobs (
        work_order_id, equipment_id, model_number, work_type,
        job_date, issues_encountered, resolution_summary, user_notes, outcome
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    """

    update_query = """
    UPDATE chat_sessions
    SET work_order_id = %s
    WHERE id = %s
    """

    update_chat_status_query = """
    UPDATE chat_sessions
    SET status = %s,
        updated_at = NOW()
    WHERE id = %s
    """

    update_work_order_query = """
    UPDATE work_orders
    SET status = %s,
        updated_at = NOW()
    WHERE work_order_id = %s
    """

    values = (
        job["work_order_id"],
        job["equipment_id"],
        job.get("model_number"),
        job.get("work_type"),
        job["job_date"],
        job.get("issues_encountered"),
        job.get("resolution_summary"),
        job.get("user_notes"),
        job.get("outcome"),
    )

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(insert_query, values)
            cur.execute(update_query, (job["work_order_id"], session_id))
            if job.get("work_order_status"):
                cur.execute(update_work_order_query, (job["work_order_status"], job["work_order_id"]))
            chat_status = job.get("chat_status")
            if chat_status in {"open", "inprogress", "completed", "escalated"}:
                cur.execute(update_chat_status_query, (chat_status, session_id))
