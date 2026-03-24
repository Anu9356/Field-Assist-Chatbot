from typing import Dict, Any


def format_job_for_qdrant(job: Dict, vector: list, job_hash: str) -> Dict[str, Any]:
    """
    Prepare job for Qdrant storage
    """

    return {
        "id": job_hash,

        "vector": vector,

        "payload": {
            "work_order_id": job.get("work_order_id"),
            "equipment_id": job.get("equipment_id"),
            "model_number": job.get("model_number"),
            "work_type": job.get("work_type"),
            "job_date": str(job.get("job_date")),

            "user_notes": job.get("user_notes"),
            "issues_encountered": job.get("issues_encountered"),
            "resolution_summary": job.get("resolution_summary"),
            "outcome": job.get("outcome"),
        }
    }