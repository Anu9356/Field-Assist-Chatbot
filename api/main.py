# api/main.py
import json
import os
import time
import logging
import nltk
from urllib.parse import unquote_plus
from typing import Optional

from fastapi import FastAPI, Request, HTTPException, BackgroundTasks, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from ingestion.minio_client import ensure_bucket
from config import MINIO_BUCKET

from api.logger import get_logger
from config import MINIO_BUCKET

from ingestion.minio_client import download_object, delete_object, list_objects
from ingestion.ingestion_pipeline import ingest

from metadata.postgres_client import (
    init_metadata_table,
    init_event_tables,
    event_already_done,
    mark_event_processing,
    mark_event_done,
    mark_event_failed,
    write_dead_letter,
    delete_document,
    init_extended_schema,       # ← NEW (appended to existing postgres_client.py)
)

from vectorstore.qdrant_client import delete_vectors, ensure_collection
from rag.rag_chain import rag_answer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("startup")

app = FastAPI(title="Field Assist RAG API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class QueryRequest(BaseModel):
    query: str


def ensure_nltk():
    try:
        nltk.data.find("tokenizers/punkt")
        logger.info("NLTK punkt tokenizer found")
        return
    except LookupError:
        pass

    try:
        nltk.data.find("tokenizers/punkt_tab")
        logger.info("NLTK punkt_tab tokenizer found")
        return
    except LookupError as e:
        logger.error("NLTK punkt tokenizer not found")
        raise RuntimeError(
            "NLTK resource punkt (or punkt_tab) is missing. Install at Docker build time."
        ) from e


@app.on_event("startup")
def startup():
    logger.info("Starting application initialization")
    ensure_nltk()
    init_metadata_table()
    init_event_tables()
    init_extended_schema()   # ← ADD THIS LINE
    ensure_collection()
    ensure_bucket(MINIO_BUCKET)
    logger.info("MinIO bucket ensured", extra={"bucket": MINIO_BUCKET})
    logger.info("Startup initialization completed")



@app.get("/health")
def health():
    return {"status": "ok"}


def _auth_ok(request: Request) -> bool:
    expected = os.getenv("MINIO_WEBHOOK_TOKEN", "minio-secret")
    auth = request.headers.get("Authorization", "")

    if auth == expected:
        return True
    if auth == f"Bearer {expected}":
        return True
    if auth.strip().replace("Bearer ", "") == expected:
        return True
    return False


@app.post("/ingest/minio-event")
async def minio_event(request: Request, background: BackgroundTasks):
    # if not _auth_ok(request):
    #     raise HTTPException(status_code=401, detail="Unauthorized MinIO webhook")

    body = await request.body()

    payload = json.loads(body.decode())
    logger.info("Received MinIO event")
    background.add_task(process_minio_event, payload)
    return {"status": "received"}


def process_minio_event(payload):
    if isinstance(payload, dict):
        records = payload.get("Records") or []
    elif isinstance(payload, list):
        records = payload
    else:
        logger.warning("MinIO event payload is neither dict nor list")
        return

    if not records:
        logger.warning("MinIO event has no Records, skipping ingestion")
        return

    for r in records:
        event_name = r.get("eventName") or r.get("EventName") or ""

        if "ObjectAccessed" in event_name:
            logger.info("Ignoring access event")
            continue

        allowed_prefixes = ("s3:ObjectCreated:", "s3:ObjectRemoved:")
        if not event_name.startswith(allowed_prefixes):
            logger.info("Ignoring non-create/delete event")
            continue

        s3 = r.get("s3") or {}
        bucket = (s3.get("bucket") or {}).get("name")
        obj = s3.get("object") or {}
        object_key = obj.get("key")
        etag = obj.get("eTag") or ""

        if not bucket or not object_key:
            logger.warning("MinIO record missing bucket/object_key")
            continue

        object_key = unquote_plus(object_key)
        event_id = f"{bucket}:{object_key}:{etag}:{event_name}"

        if event_already_done(event_id):
            logger.info("Event already processed, skipping")
            continue

        mark_event_processing(event_id, bucket, object_key, etag)

        max_retries = int(os.getenv("INGEST_MAX_RETRIES", "3"))
        base_sleep = float(os.getenv("INGEST_RETRY_BASE_SLEEP", "1.5"))

        last_err = None

        for attempt in range(1, max_retries + 1):
            try:
                if event_name.startswith("s3:ObjectRemoved:"):
                    logger.info("Processing delete event")
                    content_hashes = delete_document(document_name=object_key)
                    delete_vectors(content_hashes)
                    mark_event_done(event_id)
                    logger.info("Delete done")
                    last_err = None
                    break

                logger.info("Downloading from MinIO")
                local_path = download_object(bucket, object_key)

                logger.info("Calling ingestion pipeline")
                ingest(
                    file_path=local_path,
                    document_name=object_key,
                    bucket=bucket,
                    object_key=object_key,
                    etag=etag
                )

                mark_event_done(event_id)
                logger.info("Ingestion done")
                last_err = None
                break

            except Exception as e:
                last_err = str(e)
                logger.exception("Ingestion attempt failed", extra={"attempt": attempt})
                if attempt < max_retries:
                    time.sleep(base_sleep * (2 ** (attempt - 1)))

        if last_err:
            mark_event_failed(event_id, last_err)
            write_dead_letter(event_id, bucket, object_key, etag, last_err, payload)
            logger.error("Dead-lettered MinIO event")


@app.post("/query")
def query_rag(req: QueryRequest):
    return rag_answer(req.query)


admin_logger = get_logger("api.admin")


@app.post("/admin/reindex")
def admin_reindex(prefix: Optional[str] = None, limit: Optional[int] = None):
    bucket = MINIO_BUCKET

    try:
        object_keys = list_objects(bucket=bucket, prefix=prefix)
    except Exception:
        admin_logger.exception("Failed to list objects from MinIO")
        raise HTTPException(status_code=500, detail="Failed to list objects from MinIO")

    if limit:
        object_keys = object_keys[:limit]

    if not object_keys:
        return {"status": "no_objects", "bucket": bucket, "prefix": prefix, "count": 0}

    success = 0
    failures = []

    for key in object_keys:
        try:
            local_path = download_object(bucket, key)
            ingest(
                file_path=local_path,
                document_name=key,
                bucket=bucket,
                object_key=key,
                etag=""
            )
            success += 1
        except Exception as e:
            admin_logger.exception("Reindex failed for object")
            failures.append({"object_key": key, "error": str(e)})

    return {
        "status": "completed",
        "bucket": bucket,
        "prefix": prefix,
        "total": len(object_keys),
        "success": success,
        "failed": failures[:20],
    }


@app.delete("/admin/document")
def admin_delete_document(
    document_name: str = Query(..., description="FULL MinIO object_key stored in chunk_metadata.document_name"),
    delete_from_minio: bool = Query(False, description="Also delete the original object from MinIO"),
    bucket: str = Query(None, description="MinIO bucket (defaults to MINIO_BUCKET)")
):
    bucket = bucket or MINIO_BUCKET
    object_key = document_name

    content_hashes = delete_document(document_name=document_name)
    delete_vectors(content_hashes)

    if delete_from_minio:
        try:
            delete_object(bucket, object_key)
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Deleted vectors/metadata, but failed to delete MinIO object: {str(e)}"
            )

    return {
        "status": "deleted",
        "document_name": document_name,
        "deleted_chunks": len(content_hashes),
        "deleted_from_minio": bool(delete_from_minio),
        "bucket": bucket,
        "object_key": object_key
    }


@app.post("/admin/document/update")
def admin_update_document(
    object_key: str = Query(..., description="MinIO object key to re-ingest"),
    bucket: str = Query(None, description="MinIO bucket (defaults to MINIO_BUCKET)"),
):
    bucket = bucket or MINIO_BUCKET
    document_name = object_key

    old_hashes = delete_document(document_name=document_name)
    delete_vectors(old_hashes)

    try:
        local_path = download_object(bucket, object_key)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to download from MinIO: {str(e)}")

    try:
        ingest(
            file_path=local_path,
            document_name=document_name,
            bucket=bucket,
            object_key=object_key,
            etag=""
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Re-ingestion failed: {str(e)}")

    return {
        "status": "updated",
        "document_name": document_name,
        "bucket": bucket,
        "object_key": object_key,
        "previous_chunks_deleted": len(old_hashes),
    }
