from typing import List, Dict, Optional
from datetime import datetime

from embeddings.hf_embeddings import embed_texts
from vectorstore.qdrant_client import client
# from config import QDRANT_JOB_COLLECTION

QDRANT_JOB_COLLECTION ="job_history_embeddings"



def search_job_history(
    query: str,
    equipment_id: Optional[str] = None,
    model_number: Optional[str] = None,
    work_type: Optional[str] = None,
    limit: int = 5,
    offset: int = 0,
) -> Dict:
    """Search job history embeddings with optional filters and recency boost."""

    #  Embed query
    query_vector = embed_texts([query])[0]

    #  Build filters
    must_conditions = []

    if equipment_id:
        must_conditions.append({
            "key": "equipment_id",
            "match": {"value": equipment_id}
        })

    if model_number:
        must_conditions.append({
            "key": "model_number",
            "match": {"value": model_number}
        })

    if work_type:
        must_conditions.append({
            "key": "job_type",
            "match": {"value": work_type}
        })

    query_filter = {"must": must_conditions} if must_conditions else None

    # Search Qdrant
    results = client.search(
        collection_name=QDRANT_JOB_COLLECTION,
        query_vector=query_vector,
        limit=limit + offset,  # fetch extra for pagination
        query_filter=query_filter,
        with_payload=True
    )

    #  Recency + formatting
    formatted = []

    for r in results:
        payload = r.payload

        job_date = payload.get("job_date")
        recency_score = 0

        if job_date:
            try:
                dt = datetime.fromisoformat(job_date.replace("Z", ""))
                days_old = (datetime.utcnow() - dt).days
                recency_score = max(0, 1 - (days_old / 365))
            except:
                pass

        final_score = (r.score * 0.7) + (recency_score * 0.3)

        formatted.append({
            "score": final_score,

            # ✅ Required fields
            "work_order_id": payload.get("work_order_id"),
            "job_date": payload.get("job_date"),
            "issues_encountered": payload.get("issues_encountered"),
            "user_notes":payload.get("_notes"),
            "resolution_summary": payload.get("resolution_summary"),
            "outcome": payload.get("outcome"),

            # optional but useful
            "equipment_id": payload.get("equipment_id"),
            "model_number": payload.get("model_number"),
            "work_type": payload.get("work_type"),
        })

    #  Sort by final score
    formatted.sort(key=lambda x: x["score"], reverse=True)

    #  Pagination (most recent top)
    paginated = formatted[offset: offset + limit]

    return {
        "total_found": len(formatted),
        "returned": len(paginated),
        "results": paginated
    }
