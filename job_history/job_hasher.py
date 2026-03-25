import uuid
import json
from typing import Dict


def generate_job_hash(job: Dict) -> str:
    """
    Generate stable UUID based on meaningful job content.
    """

    hash_input = {
        "work_order_id": job.get("work_order_id"),
        "equipment_id": job.get("equipment_id"),
        "model_number": job.get("model_number"),
        "work_type": job.get("work_type"),

        # core semantic fields
        "issues_encountered": job.get("issues_encountered"),
        "resolution_summary": job.get("resolution_summary"),
    }

    # Normalize values (VERY IMPORTANT)
    normalized = {
        k: (str(v).strip().lower() if v else "")
        for k, v in hash_input.items()
    }

    # Convert to stable string
    base_string = json.dumps(normalized, sort_keys=True)

    # Generate deterministic UUID
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, base_string))