from fastapi import APIRouter
from historical_jobs.models import HistoricalJobBatch
from historical_jobs.ingestion_pipeline import ingest_historical_jobs

router = APIRouter()


@router.post("/historical-jobs/ingest")
def ingest_jobs(data: HistoricalJobBatch):

    result = ingest_historical_jobs(data.jobs)

    return result