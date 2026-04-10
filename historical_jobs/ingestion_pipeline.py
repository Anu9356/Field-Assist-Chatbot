from .service import insert_jobs_bulk
from api.logger import get_logger
from job_history.job_embedder import embed_job
from job_history.job_hasher import generate_job_hash
from retrieval.job_formatter import format_job_for_qdrant
from retrieval.job_vector_store import upsert_job_vectors

logger = get_logger("historical_jobs.ingestion")


def ingest_historical_jobs(job, session_id, user):   # ← `jobs` → `job`
    """Persist a historical job and index it in the vector store."""

    if not job:
        logger.warning("No job received for ingestion")
        return {"status": "no_data", "records": 0, "embedded": 0}

    logger.info("Starting ingestion for 1 job")

    # Step 1: Convert Pydantic → dict
    job_dict = job  # ← single dict, not a list

    # Step 2: Store in PostgreSQL
    try:
        insert_jobs_bulk(job_dict, session_id, user)   # ← single dict
        logger.info("Inserted 1 job into PostgreSQL")
    except Exception as e:
        logger.exception("PostgreSQL insertion failed")
        raise

    # Step 3: Embedding + formatting
    qdrant_ready_jobs = []
    job_id = job_dict.get("job_id")

    try:
        text, vector = embed_job(job_dict)
        job_hash = generate_job_hash(job_dict)
        formatted = format_job_for_qdrant(job_dict, vector, job_hash)
        qdrant_ready_jobs.append(formatted)
    except Exception as e:
        logger.exception(f"Embedding failed for job_id={job_id}")

    # Step 4: Store in Qdrant
    if qdrant_ready_jobs:
        try:
            upsert_job_vectors(qdrant_ready_jobs)
            logger.info("Stored 1 job embedding in Qdrant")
        except Exception as e:
            logger.exception("Qdrant storage failed")
            raise
    else:
        logger.warning("Job was not embedded successfully")

    logger.info("Ingestion pipeline completed successfully")

    return {
        "status": "ingested",
        "records": 1,
        "embedded": len(qdrant_ready_jobs)
    }