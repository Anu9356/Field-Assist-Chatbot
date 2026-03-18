from .service import insert_jobs_bulk


def ingest_historical_jobs(jobs):

    jobs_dict = [j.dict() for j in jobs]

    insert_jobs_bulk(jobs_dict)

    return {
        "status": "ingested",
        "records": len(jobs_dict)
    }
