from .service import insert_jobs_bulk
from api.logger import get_logger
from job_history.job_embedder import embed_job
from job_history.job_hasher import generate_job_hash
from retrieval.job_formatter import format_job_for_qdrant
from retrieval.job_vector_store import upsert_job_vectors

logger = get_logger("historical_jobs.ingestion")


def ingest_historical_jobs(jobs):

    if not jobs:
        logger.warning("No jobs received for ingestion")
        return {
            "status": "no_data",
            "records": 0,
            "embedded": 0
        }

    logger.info(f"Starting ingestion for {len(jobs)} jobs")

    # Step 1: Convert Pydantic → dict
    jobs_dict = [j.dict() for j in jobs]

    # Step 2: Store in PostgreSQL
    try:
        insert_jobs_bulk(jobs_dict)
        logger.info(f"Inserted {len(jobs_dict)} jobs into PostgreSQL")
    except Exception as e:
        logger.exception("PostgreSQL insertion failed")
        raise

    # Step 3: Embedding + formatting
    qdrant_ready_jobs = []

    for job in jobs_dict:
        job_id = job.get("job_id")

        try:
            text, vector = embed_job(job)

            job_hash = generate_job_hash(job)

            formatted = format_job_for_qdrant(job, vector, job_hash)

            qdrant_ready_jobs.append(formatted)

        except Exception as e:
            logger.exception(f"Embedding failed for job_id={job_id}")

    # Step 4: Store in Qdrant
    if qdrant_ready_jobs:
        try:
            upsert_job_vectors(qdrant_ready_jobs)
            logger.info(f"Stored {len(qdrant_ready_jobs)} job embeddings in Qdrant")
        except Exception as e:
            logger.exception("Qdrant storage failed")
            raise
    else:
        logger.warning("No jobs were embedded successfully")

    logger.info("Ingestion pipeline completed successfully")

    return {
        "status": "ingested",
        "records": len(jobs_dict),
        "embedded": len(qdrant_ready_jobs)
    }