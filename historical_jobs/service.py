from typing import List
from psycopg2.extras import execute_values
from metadata.db import _conn


def insert_jobs_bulk(jobs: List[dict]):

    query = """
    INSERT INTO historical_jobs (
        job_id,
        equipment_id,
        model_number,
        job_type,
        job_date,
        technician_name,
        technician_email,
        issues_encountered,
        resolution_summary,
        technician_notes,
        outcome
    )
    VALUES %s
    """

    values = [
        (
            j["job_id"],
            j["equipment_id"],
            j.get("model_number"),
            j.get("job_type"),
            j["job_date"],
            j.get("technician_name"),
            j.get("technician_email"),
            j.get("issues_encountered"),
            j.get("resolution_summary"),
            j.get("technician_notes"),
            j.get("outcome"),
        )
        for j in jobs
    ]

    with _conn() as conn:
        with conn.cursor() as cur:
            execute_values(cur, query, values, page_size=1000)
