# api/main.py
import os
import time
import logging
import nltk
from urllib.parse import unquote_plus
from typing import Optional
from rag.rag_chain import rag_answer
from fastapi import FastAPI, Request, HTTPException, BackgroundTasks, Query
from fastapi.middleware.cors import CORSMiddleware
from rag.rag_chain import rag_answer
from pydantic import BaseModel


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
)

from vectorstore.qdrant_client import delete_vectors, ensure_collection

# ----------------------------
# Logging
# ----------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("startup")

# ----------------------------
# FastAPI app
# ----------------------------
app = FastAPI(
    title="Field Assist RAG API",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class QueryRequest(BaseModel):
    query: str

# ----------------------------
# NLTK SAFE CHECK (NO DOWNLOAD)
# ----------------------------
def ensure_nltk():
    try:
        nltk.data.find("tokenizers/punkt")
        logger.info("NLTK punkt tokenizer found ✔")
        return
    except LookupError:
        pass

    try:
        nltk.data.find("tokenizers/punkt_tab")
        logger.info("NLTK punkt_tab tokenizer found ✔")
        return
    except LookupError as e:
        logger.error("NLTK punkt tokenizer NOT found ❌")
        raise RuntimeError(
            "NLTK resource 'punkt' (or punkt_tab) is missing.\n"
            "It must be installed at Docker build time.\n"
            "Fix Dockerfile, NOT runtime."
        ) from e

# ----------------------------
# Startup hook
# ----------------------------
@app.on_event("startup")
def startup():
    logger.info("Starting application initialization...")
    ensure_nltk()

    init_metadata_table()
    init_event_tables()
    ensure_collection()  # ✅ ensure Qdrant collection exists at startup

    logger.info("Startup initialization completed successfully ✅")


# ----------------------------
# Health check
# ----------------------------
@app.get("/health")
def health():
    return {"status": "ok"}


# ----------------------------
# MinIO webhook endpoint
# ----------------------------
def _auth_ok(request: Request) -> bool:
    """
    docker-compose sets:
      MINIO_NOTIFY_WEBHOOK_AUTH_TOKEN_ingest: "minio-secret"

    We validate it using ENV:
      MINIO_WEBHOOK_TOKEN=minio-secret
    """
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
    if not _auth_ok(request):
        raise HTTPException(status_code=401, detail="Unauthorized MinIO webhook")

    payload = await request.json()
    logger.info(f"Received MinIO event: {payload}")

    # only process if it looks like an event
    background.add_task(process_minio_event, payload)
    return {"status": "received"}


def process_minio_event(payload):
    """
    Accepts MinIO webhook payload in either of these formats:
      A) {"Records": [ ... ]}   (AWS/S3 style)
      B) [ ... ]               (MinIO can send list directly)
    """
    # Normalize to "records" list
    if isinstance(payload, dict):
        records = payload.get("Records") or []
    elif isinstance(payload, list):
        records = payload
    else:
        logger.warning("MinIO event payload is neither dict nor list", extra={"type": str(type(payload))})
        return

    if not records:
        logger.warning("MinIO event has no Records (empty payload) — skipping ingestion")
        return

    for r in records: 
        event_name = r.get("eventName") or r.get("EventName") or ""

        # Ignore ALL read/access events (Head/Get)
        if "ObjectAccessed" in event_name:
            logger.info("Ignoring access event", extra={"event": event_name})
            continue
        # Only allow create/delete (ingest or delete)
        allowed_prefixes = ("s3:ObjectCreated:", "s3:ObjectRemoved:")
        if not event_name.startswith(allowed_prefixes):
            logger.info("Ignoring non-create/delete event", extra={"event": event_name})
            continue
        s3 = r.get("s3") or {}
        bucket = (s3.get("bucket") or {}).get("name")
        obj = s3.get("object") or {}
        object_key = obj.get("key")
        etag = obj.get("eTag") or ""

        if not bucket or not object_key:
            logger.warning("MinIO record missing bucket/object_key", extra={"record": r})
            continue

        object_key = unquote_plus(object_key)
        event_id = f"{bucket}:{object_key}:{etag}"

        if event_already_done(event_id):
            logger.info("Event already processed, skipping", extra={"event_id": event_id})
            continue

        mark_event_processing(event_id, bucket, object_key, etag)

        max_retries = int(os.getenv("INGEST_MAX_RETRIES", "3"))
        base_sleep = float(os.getenv("INGEST_RETRY_BASE_SLEEP", "1.5"))

        last_err = None
        for attempt in range(1, max_retries + 1):
            try:
                logger.info("Downloading from MinIO", extra={"bucket": bucket, "object_key": object_key})
                local_path = download_object(bucket, object_key)

                logger.info("Calling ingestion pipeline", extra={"file": local_path})
                ingest(
                    file_path=local_path,
                    document_name=object_key,
                    bucket=bucket,
                    object_key=object_key,
                )

                mark_event_done(event_id)
                logger.info("Ingestion done", extra={"event_id": event_id})
                last_err = None
                break

            except Exception as e:
                last_err = str(e)
                logger.exception("Ingestion attempt failed", extra={"event_id": event_id, "attempt": attempt})
                if attempt < max_retries:
                    time.sleep(base_sleep * (2 ** (attempt - 1)))

        if last_err:
            mark_event_failed(event_id, last_err)
            write_dead_letter(event_id, bucket, object_key, etag, last_err, payload)
            logger.error("Dead-lettered MinIO event", extra={"event_id": event_id})


@app.post("/query")
def query_rag(req: QueryRequest):
    return rag_answer(req.query)
# ─────────────────────────────────────────────
# Admin – Reindex / Rebuild
# ─────────────────────────────────────────────
admin_logger = get_logger("api.admin")


@app.post("/admin/reindex")
def admin_reindex(prefix: Optional[str] = None, limit: Optional[int] = None):
    """
    Option 2:
      document_name == full object_key

    Re-ingest all objects from MinIO bucket.

    Optional:
      - prefix: only reindex objects under this prefix
      - limit: limit number of files (useful for testing)
    """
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
                document_name=key,  # ✅ Option 2
                bucket=bucket,
                object_key=key
            )
            success += 1
        except Exception as e:
            admin_logger.exception("Reindex failed for object", extra={"bucket": bucket, "object_key": key})
            failures.append({"object_key": key, "error": str(e)})

    return {
        "status": "completed",
        "bucket": bucket,
        "prefix": prefix,
        "total": len(object_keys),
        "success": success,
        "failed": failures[:20],
    }


# ─────────────────────────────────────────────
# Admin – Document delete / update (Option 2)
# ─────────────────────────────────────────────

@app.delete("/admin/document")
def admin_delete_document(
    document_name: str = Query(..., description="FULL MinIO object_key stored in chunk_metadata.document_name (Option 2)"),
    delete_from_minio: bool = Query(False, description="Also delete the original object from MinIO"),
    bucket: str = Query(None, description="MinIO bucket (defaults to MINIO_BUCKET)")
):
    """
    Option 2:
      document_name == full object_key

    Deletes a document end-to-end:
      1) Delete Postgres metadata rows (returns content_hash list)
      2) Delete Qdrant vectors by content_hash IDs
      3) Optional: delete the original object in MinIO using the same object_key
    """
    bucket = bucket or MINIO_BUCKET
    object_key = document_name  # ✅ Option 2 mapping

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
    object_key: str = Query(..., description="MinIO object key to re-ingest (Option 2)"),
    bucket: str = Query(None, description="MinIO bucket (defaults to MINIO_BUCKET)"),
):
    """
    Option 2:
      document_name == full object_key

    Update = Re-ingest flow:
      1) Delete existing vectors + metadata for document_name (same as object_key)
      2) Download the latest object from MinIO
      3) Run ingest() again
    """
    bucket = bucket or MINIO_BUCKET
    document_name = object_key  # ✅ Option 2

    old_hashes = delete_document(document_name=document_name)
    delete_vectors(old_hashes)

    try:
        local_path = download_object(bucket, object_key)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to download from MinIO: {str(e)}")

    try:
        ingest(
            file_path=local_path,
            document_name=document_name,  # ✅ Option 2
            bucket=bucket,
            object_key=object_key,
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
