# api/main.py
import json
import os
import time
import logging
import nltk
import io
from urllib.parse import unquote_plus
from typing import Optional, List

from fastapi import FastAPI, Request, HTTPException, BackgroundTasks, Query, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
from pathlib import Path
nltk.download("punkt")
nltk.download("punkt_tab")
# Explicit path so .env is always found regardless of where uvicorn is launched from
# api/main.py → parent = api/ → parent = field-assist/ (project root)
_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_ENV_PATH)
from api.logger import get_logger
from config import MINIO_BUCKET

from integration.n8n_client import send_to_n8n
from fastapi import BackgroundTasks
from ingestion.minio_client import (
    ensure_bucket, 
    download_object, 
    delete_object, 
    list_objects,
    minio_client as raw_minio_client 
)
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
    delete_by_object_key,   # make sure this exists in postgres_client.py
    init_extended_schema,       # ← NEW (appended to existing postgres_client.py)
)

from vectorstore.qdrant_client import (
    ensure_collection,
    delete_vectors,                 # uuid5-by-content-hash delete
    delete_vectors_by_object_key,   # filter-based delete for legacy cleanup
)

from rag.rag_chain import rag_answer

logging.basicConfig(level=logging.INFO)
startup_logger = logging.getLogger("startup")
admin_logger = get_logger("api.admin")
logger = get_logger("api.main")

HIGHLIGHT_PREFIX = os.getenv("HIGHLIGHT_PREFIX", "highlights/")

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
        startup_logger.info("NLTK punkt tokenizer found")
        return
    except LookupError:
        pass

    try:
        nltk.data.find("tokenizers/punkt_tab")
        startup_logger.info("NLTK punkt_tab tokenizer found")
        return
    except LookupError as e:
        startup_logger.error("NLTK punkt tokenizer not found")
        raise RuntimeError(
            "NLTK resource punkt (or punkt_tab) is missing. Install at Docker build time."
        ) from e


@app.on_event("startup")
def startup():
    startup_logger.info("Starting application initialization")
    ensure_nltk()
    init_metadata_table()
    init_event_tables()
    init_extended_schema()   # ← ADD THIS LINE
    ensure_collection()
    ensure_bucket(MINIO_BUCKET)
    startup_logger.info("MinIO bucket ensured", extra={"bucket": MINIO_BUCKET})
    startup_logger.info("Startup initialization completed")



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
    """
    MinIO webhook entrypoint.
    """
    startup_logger.info("🚨 [DEBUG] --- MINIO WEBHOOK HIT ENDPOINT ---")
    
    if not _auth_ok(request):
        startup_logger.error(f"🚨 [DEBUG] AUTH FAILED! Received Headers: {request.headers.get('Authorization')}")
        raise HTTPException(status_code=401, detail="Unauthorized MinIO webhook")

    payload = await request.json()
    startup_logger.info(f"🚨 [DEBUG] Payload Received: {str(payload)[:200]}...")
    background.add_task(process_minio_event, payload)
    return {"status": "received"}


def process_minio_event(payload):
    """
    Handles create/delete events from MinIO.
    Never ingest derived artifacts under highlights/.
    Implements replace behavior for same object_key uploads.
    """
    if isinstance(payload, dict):
        records = payload.get("Records") or []
    elif isinstance(payload, list):
        records = payload
    else:
        startup_logger.warning("MinIO event payload is neither dict nor list")
        return

    if not records:
        startup_logger.warning("MinIO event has no Records, skipping ingestion")
        return

    for r in records:
        event_name = r.get("eventName") or r.get("EventName") or ""

        if "ObjectAccessed" in event_name:
            startup_logger.info("Ignoring access event")
            continue

        allowed_prefixes = ("s3:ObjectCreated:", "s3:ObjectRemoved:")
        if not event_name.startswith(allowed_prefixes):
            startup_logger.info("Ignoring non-create/delete event")
            continue

        s3 = r.get("s3") or {}
        bucket = (s3.get("bucket") or {}).get("name")
        obj = s3.get("object") or {}

        object_key = obj.get("key")
        if not bucket or not object_key:
            startup_logger.warning("MinIO record missing bucket/object_key")
            continue

        object_key = unquote_plus(object_key)

        if object_key.startswith(HIGHLIGHT_PREFIX):
            startup_logger.info(
                "Skipping derived artifact event",
                extra={"bucket": bucket, "object_key": object_key, "event": event_name},
            )
            continue

        etag = obj.get("eTag") or obj.get("etag") or obj.get("ETag") or ""
        sequencer = obj.get("sequencer") or ""
        size = obj.get("size") or ""

        fingerprint = sequencer or etag or str(size) or "no-fingerprint"
        event_id = f"{bucket}:{object_key}:{event_name}:{fingerprint}"

        startup_logger.info(
            "MinIO event details",
            extra={
                "bucket": bucket,
                "object_key": object_key,
                "event": event_name,
                "etag": etag,
                "sequencer": sequencer,
                "size": size,
                "event_id": event_id,
            },
        )

        if event_already_done(event_id):
            startup_logger.info("Event already processed, skipping", extra={"event_id": event_id})
            continue

        mark_event_processing(event_id, bucket, object_key, etag)

        max_retries = int(os.getenv("INGEST_MAX_RETRIES", "3"))
        base_sleep = float(os.getenv("INGEST_RETRY_BASE_SLEEP", "1.5"))

        last_err = None

        for attempt in range(1, max_retries + 1):
            try:
                # DELETE EVENT
                if event_name.startswith("s3:ObjectRemoved:"):
                    startup_logger.info("Processing delete event", extra={"object_key": object_key})

                    content_hashes = delete_by_object_key(object_key)
                    if content_hashes:
                        delete_vectors(content_hashes)

                    delete_vectors_by_object_key(object_key)

                    mark_event_done(event_id)
                    startup_logger.info("Delete done", extra={"deleted_chunks": len(content_hashes or [])})
                    last_err = None
                    break

                # CREATE / UPDATE EVENT (REPLACE)
                old_hashes = delete_by_object_key(object_key)
                if old_hashes:
                    delete_vectors(old_hashes)

                delete_vectors_by_object_key(object_key)

                startup_logger.info(
                    "Replaced existing document",
                    extra={"object_key": object_key, "deleted_chunks": len(old_hashes or [])},
                )

                startup_logger.info("Downloading from MinIO", extra={"object_key": object_key})
                local_path = download_object(bucket, object_key)

                startup_logger.info("Calling ingestion pipeline", extra={"object_key": object_key})
                ingest(
                    file_path=local_path,
                    document_name=object_key,
                    bucket=bucket,
                    object_key=object_key,
                    etag=etag,
                )

                mark_event_done(event_id)
                startup_logger.info("Ingestion done", extra={"object_key": object_key})
                last_err = None
                break

            except Exception as e:
                last_err = str(e)
                startup_logger.exception(
                    "Ingestion attempt failed",
                    extra={"attempt": attempt, "object_key": object_key, "event_id": event_id},
                )
                if attempt < max_retries:
                    time.sleep(base_sleep * (2 ** (attempt - 1)))

        if last_err:
            mark_event_failed(event_id, last_err)
            write_dead_letter(event_id, bucket, object_key, etag, last_err, payload)
            startup_logger.error("Dead-lettered MinIO event", extra={"event_id": event_id})



@app.post("/query")
def query_rag(req: QueryRequest, debug: bool = Query(False, description="Return full response when true")):
    full = rag_answer(req.query)

    n8n_payload = {
        "name_of_technician": "Anubhav Dhage",
        "technician_id": "TC001",
        "task_id": "TASK1",
        "scession_id": "xyz",
        "task_name": "handelling sf6 gas",
        "task_description": "this task contain handeling the sf6 gas and the corresponding equipment by going to the location",
        "location": "pune",

        "query": req.query,
        "answer": full.get("answer"),

        "confidence_score": full.get("confidence_score", 0),
        "confidence_label": full.get("confidence_label", "LOW"),
        "confidence_reason": full.get("confidence_reason", ""),

        "citations": full.get("citations", []),
        "highlighted_pdf_url": full.get("highlighted_pdf_url"),
        "time_taken_seconds": (
            (full.get("timing") or {}).get("total_s")
        )
    }

    n8n_response = send_to_n8n(n8n_payload)

    if debug:
        return full

    # debug=false: compact but still includes clickable citations + time
    return {
        "answer": full.get("answer"),
        "confidence_score": full.get("confidence_score"),
        "confidence_label": full.get("confidence_label"),
        "confidence_reason": full.get("confidence_reason"),
        "citations": (full.get("citations") or [])[:3],   # ✅ clickable file_url
        "highlighted_pdf_url": full.get("highlighted_pdf_url"),
        "time_taken_seconds": (full.get("timing") or {}).get("total_s"),
        "n8n_response": n8n_response,
    }

# ===============================================================================
#  NEW ENDPOINTS FOR ADMIN DASHBOARD INTEGRATION
# ===============================================================================

@app.get("/admin/get_documents")
def list_documents():
    """
    Returns a list of files currently in MinIO.
    This is the Source of Truth for the Admin Dashboard.
    """
    try:
        objects = raw_minio_client.list_objects(MINIO_BUCKET, recursive=True)
        
        documents = []
        for obj in objects:
            # Skip internal artifacts (like highlights or thumbnails)
            if obj.object_name.startswith(HIGHLIGHT_PREFIX):
                continue
            
            # Formatting
            size_mb = f"{obj.size / 1024 / 1024:.2f} MB"
            ext = obj.object_name.split('.')[-1].upper() if '.' in obj.object_name else "FILE"

            file_url = raw_minio_client.presigned_get_object(
                    MINIO_BUCKET, 
                    obj.object_name
                )
            
            documents.append({
                "id": obj.object_name,
                "name": obj.object_name,
                "type": ext,
                "size": size_mb,
                "uploaded_at": obj.last_modified.isoformat() if obj.last_modified else "",
                "status": "Indexed", 
                "file_url": file_url,
            })
            
        return documents

    except Exception as e:
        logger.error(f"Failed to list documents: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch document list")

# api/main.py

# ... imports ...

@app.post("/admin/upload")
async def upload_documents(files: List[UploadFile] = File(...)):
    """
    Direct upload from React UI -> MinIO.
    SYNCHRONOUSLY triggers 'process_minio_event' to ensure file is indexed 
    before returning response.
    """
    uploaded = []

    for file in files:
        try:
            content = await file.read()
            file_size = len(content)
            
            # 1. Upload to MinIO
            # We capture the result to get the ETag for the event payload
            result = raw_minio_client.put_object(
                MINIO_BUCKET,
                file.filename,
                io.BytesIO(content),
                length=file_size,
                content_type=file.content_type or "application/octet-stream"
            )
            
            logger.info(f"Uploaded {file.filename} to MinIO")
            
            # 2. Construct Synthetic MinIO Event Payload
            # This allows us to reuse the ROBUST 'process_minio_event' logic
            # exactly as if it came from a webhook.
            synthetic_payload = {
                "Records": [
                    {
                        "eventName": "s3:ObjectCreated:Put",
                        "s3": {
                            "bucket": {
                                "name": MINIO_BUCKET
                            },
                            "object": {
                                "key": file.filename,
                                "eTag": result.etag if result else "manual-upload",
                                "size": file_size
                            }
                        }
                    }
                ]
            }

            # 3. Trigger Ingestion SYNCHRONOUSLY
            # We call the function directly (no background_task)
            # This blocks the request until ingestion is finished.
            logger.info(f"Starting synchronous ingestion for {file.filename}")
            process_minio_event(synthetic_payload)
            
            # If we reached here without exception, it is Indexed.
            uploaded.append({
                "id": file.filename, 
                "name": file.filename, 
                "status": "Indexed", # Real status!
                "size": f"{file_size / 1024 / 1024:.2f} MB",
                "uploaded_at": time.strftime('%Y-%m-%dT%H:%M:%S')
            })
            
        except Exception as e:
            logger.error(f"Upload/Ingest failed for {file.filename}: {e}")
            # If you want the UI to show an error for this specific file but keep others:
            uploaded.append({
                "id": file.filename, 
                "name": file.filename, 
                "status": "Failed",
                "error": str(e)
            })
            # If you prefer to fail the whole batch, uncomment: raise e
            
    return uploaded


@app.post("/admin/reindex")
def admin_reindex(prefix: Optional[str] = None, limit: Optional[int] = None):
    bucket = MINIO_BUCKET

    try:
        object_keys = list_objects(bucket=bucket, prefix=prefix)
    except Exception:
        admin_logger.exception("Failed to list objects from MinIO")
        raise HTTPException(status_code=500, detail="Failed to list objects from MinIO")

    object_keys = [k for k in object_keys if not (k or "").startswith(HIGHLIGHT_PREFIX)]
    if limit:
        object_keys = object_keys[:limit]

    if not object_keys:
        return {"status": "no_objects", "bucket": bucket, "prefix": prefix, "count": 0}

    success = 0
    failures = []

    for key in object_keys:
        try:
            old_hashes = delete_by_object_key(key)
            if old_hashes:
                delete_vectors(old_hashes)
            delete_vectors_by_object_key(key)

            local_path = download_object(bucket, key)
            ingest(
                file_path=local_path,
                document_name=key,
                bucket=bucket,
                object_key=key,
                etag="",
            )
            success += 1
        except Exception as e:
            admin_logger.exception("Reindex failed for object", extra={"object_key": key})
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
    delete_from_minio: bool = Query(True, description="Also delete the original object from MinIO"),
    bucket: str = Query(None, description="MinIO bucket (defaults to MINIO_BUCKET)"),
):
    """
    CASCADE DELETE a document across all tables:
    - document_relationships
    - document_equipment  
    - chunk_metadata
    - documents
    - orphaned equipment entries
    - Qdrant vectors
    - (optional) MinIO object
    """
    from metadata.postgres_client import delete_document_cascade
    
    bucket = bucket or MINIO_BUCKET
    object_key = document_name
    
    # Define vector deletion callback
    def delete_vectors_fn(content_hashes):
        if content_hashes:
            delete_vectors(content_hashes)
            delete_vectors_by_object_key(object_key)
    
    # Cascade delete from all tables + vectors
    result = delete_document_cascade(
        object_key=object_key,
        delete_vectors_callback=delete_vectors_fn
    )
    
    # Optionally delete from MinIO
    if delete_from_minio:
        try:
            delete_object(bucket, object_key)
            result["deleted_from_minio"] = True
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Deleted from DB/Qdrant, but MinIO deletion failed: {str(e)}",
            )
    else:
        result["deleted_from_minio"] = False
    
    result["bucket"] = bucket
    result["status"] = "cascade_delete_complete"
    
    return result

@app.post("/admin/document/update")
def admin_update_document(
    object_key: str = Query(..., description="MinIO object key to re-ingest"),
    bucket: str = Query(None, description="MinIO bucket (defaults to MINIO_BUCKET)"),
):
    bucket = bucket or MINIO_BUCKET
    document_name = object_key

    old_hashes = delete_by_object_key(object_key)
    if old_hashes:
        delete_vectors(old_hashes)
    delete_vectors_by_object_key(object_key)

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
            etag="",
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Re-ingestion failed: {str(e)}")

    return {
        "status": "updated",
        "document_name": document_name,
        "bucket": bucket,
        "object_key": object_key,
        "previous_chunks_deleted": len(old_hashes or []),
    }