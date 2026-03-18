from fastapi import APIRouter,Query
from historical_jobs.models import HistoricalJobBatch
from historical_jobs.ingestion_pipeline import ingest_historical_jobs
from job_history.job_search import search_job_history

from job_history.llm_query_parser import extract_filters_with_llm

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
        job_type=filters["job_type"],
        limit=limit,
        offset=offset
    )

    result["applied_filters"] = filters

    return result