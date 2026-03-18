from typing import Dict, Any


def format_job_for_qdrant(job: Dict, vector: list, job_hash: str) -> Dict[str, Any]:
    """
    Prepare job for Qdrant storage
    """

    return {
        "id": job_hash,

        "vector": vector,

        "payload": {
            "job_id": job.get("job_id"),
            "equipment_id": job.get("equipment_id"),
            "model_number": job.get("model_number"),
            "job_type": job.get("job_type"),
            "job_date": str(job.get("job_date")),

            "technician_name": job.get("technician_name"),
            "technician_email": job.get("technician_email"),

            "technician_notes": job.get("technician_notes"),
            "issues_encountered": job.get("issues_encountered"),
            "resolution_summary": job.get("resolution_summary"),
            "outcome": job.get("outcome"),
        }
    }