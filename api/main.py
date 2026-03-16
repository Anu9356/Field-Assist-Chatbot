# api/main.py
import io
import logging
import os
import time
import json
from urllib.parse import unquote_plus
from typing import List, Optional, Dict

import nltk
from fastapi import FastAPI, Request, HTTPException, BackgroundTasks, Query, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from api.logger import get_logger
from config import MINIO_BUCKET

from integration.n8n_client import send_to_n8n

from rag.memory_manager import MemoryManager
from llm.groq_langchain_adapter import GroqLangChainAdapter

_memory_manager = MemoryManager(GroqLangChainAdapter())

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
    delete_by_object_key,
    init_extended_schema,
    create_chat_session,
    list_active_sessions,
    get_full_chat_history,
    init_diagram_index,               # EPIC-04: diagram index table
)

from metadata.chat import (
    delete_chat_session,
    
)

from metadata.chat import (
    delete_chat_session,
    
)

from vectorstore.qdrant_client import (
    ensure_collection,
    delete_vectors,
    delete_vectors_by_object_key,
)

from rag.rag_chain import rag_answer,rag_answer_with_memory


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

class ChatRequest(BaseModel):
    query: str

class NewSessionRequest(BaseModel):
    user_id: Optional[str] = None
    title: Optional[str] = "New Chat"

@app.post("/chat/new")
def create_new_chat(
    user_id: Optional[str] = Query(None, description="User ID"),
    title: Optional[str] = Query("New Chat", description="Session title"),
):
    session_id = create_chat_session(user_id=user_id, title=title)
    return {
        "session_id": session_id,
        "title":      title,
        "user_id":    user_id,
    }

@app.post("/chat/{session_id}")
def chat_with_memory(
    session_id: str,
    req: ChatRequest,
    debug: bool = Query(False)
):
    result = rag_answer_with_memory(req.query, session_id)

    if debug:
        return result

    return {
        "answer": result.get("answer"),
        "confidence_score": result.get("confidence_score"),
        "confidence_label": result.get("confidence_label"),
        "confidence_reason": result.get("confidence_reason"),
        "citations": _dedup_citations((result.get("citations") or [])[:6])[:3],
        "visual": result.get("visual"),           # EPIC-04: diagram viewer data
        "conflicts": result.get("conflicts"),
        # "highlighted_pdf_url": result.get("highlighted_pdf_url"),
        "time_taken_seconds": (result.get("timing") or {}).get("total_s"),
        "metadata": result.get("metadata"),
    }


@app.get("/chat/list")
def list_chats(user_id: Optional[str] = Query(None, description="Filter sessions by user_id")):
    """List all sessions, optionally filtered by user_id."""
    sessions = list_active_sessions(user_id=user_id)
    return sessions

@app.get("/chat/{session_id}/history")
def get_chat_history(session_id: str):
    history = get_full_chat_history(session_id)
    return {
        "session_id": session_id,
        "messages": history
    }

@app.delete("/chat/{session_id}")
def delete_session(session_id: str):
    """
    Delete a session and all its messages.
    Also evicts from RAM cache.
    """
    _memory_manager.evict(session_id)
    deleted = delete_chat_session(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    return {
        "deleted":    True,
        "session_id": session_id,
    }


@app.get("/chat/{session_id}/context")
def get_session_ctx(session_id: str):
    """
    Restore context for a returning user.
    Returns summary + raw context + recent messages.
    Warms RAM cache from DB automatically.
    """
    ctx = _memory_manager.get_session_context_for_user(session_id)
    if not ctx.get("found"):
        raise HTTPException(status_code=404, detail="Session not found")
    return ctx



def ensure_nltk_nonfatal() -> bool:
    """
    In Docker you download punkt/punkt_tab in the Dockerfile.
    This function must never crash startup; it only logs and returns status.
    """
    try:
        nltk.data.find("tokenizers/punkt")
        startup_logger.info("NLTK punkt tokenizer found")
        return True
    except LookupError:
        pass

    try:
        nltk.data.find("tokenizers/punkt_tab")
        startup_logger.info("NLTK punkt_tab tokenizer found")
        return True
    except LookupError:
        startup_logger.warning(
            "NLTK punkt resources not found. Falling back to regex sentence splitting where applicable."
        )
        return False


@app.on_event("startup")
def startup():
    startup_logger.info("Starting application initialization")
    ensure_nltk_nonfatal()
    init_metadata_table()
    init_event_tables()
    init_extended_schema()
    init_diagram_index()               # EPIC-04: diagram index table
    ensure_collection()
    ensure_bucket(MINIO_BUCKET)
    startup_logger.info("MinIO bucket ensured", extra={"bucket": MINIO_BUCKET})
    startup_logger.info("Startup initialization completed")


def _dedup_citations(citations: list) -> list:
    """Remove duplicate citations with same doc + page."""
    seen = set()
    out = []
    for c in citations:
        key = (c.get("document_name") or c.get("doc_name"), c.get("page_number"))
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/proxy/file")
def proxy_file(bucket: str = Query(...), key: str = Query(...)):
    """
    Stream a file from MinIO to the browser.
    Used by DiagramViewer so the browser never needs to reach MinIO directly.
    The iframe src becomes: http://localhost:8000/proxy/file?bucket=...&key=...#page=N
    """
    from fastapi.responses import StreamingResponse
    try:
        response = raw_minio_client.get_object(bucket, key)
        # Detect content type
        content_type = "application/pdf" if key.lower().endswith(".pdf") else "application/octet-stream"
        return StreamingResponse(
            response,
            media_type=content_type,
            headers={
                "Content-Disposition": f"inline; filename=\"{key.split('/')[-1]}\"",
                "Cache-Control": "private, max-age=3600",
            },
        )
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"File not found: {key}")


@app.get("/proxy/page")
def proxy_page(bucket: str = Query(...), key: str = Query(...), page: int = Query(1)):
    """
    Extract a single page from a PDF in MinIO and stream it to the browser.
    The DiagramViewer iframe uses this so it shows exactly the right diagram page.
    e.g. /proxy/page?bucket=equipments-manuals&key=Manual.pdf&page=2
    """
    import io
    from fastapi.responses import StreamingResponse
    # Guard: only PDFs can be page-extracted
    if not key.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail=f"Page extraction only supported for PDF files, got: {key}")

    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        from PyPDF2 import PdfReader, PdfWriter

    try:
        response = raw_minio_client.get_object(bucket, key)
        pdf_bytes = response.read()
        reader = PdfReader(io.BytesIO(pdf_bytes))
        total = len(reader.pages)
        # clamp page to valid range (1-indexed)
        page_idx = max(0, min(page - 1, total - 1))
        writer = PdfWriter()
        writer.add_page(reader.pages[page_idx])
        out = io.BytesIO()
        writer.write(out)
        out.seek(0)
        filename = key.split("/")[-1].replace(".pdf", f"_p{page}.pdf")
        return StreamingResponse(
            out,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'inline; filename="{filename}"',
                "Cache-Control": "private, max-age=3600",
            },
        )
    except Exception as e:
        logger.error("proxy_page failed", extra={"key": key, "page": page, "error": str(e)})
        raise HTTPException(status_code=404, detail=f"Could not extract page {page} from {key}")


def _auth_ok(request: Request) -> bool:
    expected = os.getenv("MINIO_WEBHOOK_TOKEN", "minio-secret")
    auth = request.headers.get("Authorization", "") or ""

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
    startup_logger.info("MinIO webhook endpoint hit")

    if not _auth_ok(request):
        startup_logger.error(
            "Authorization failed for MinIO webhook",
            extra={"auth_header": request.headers.get("Authorization")},
        )
        raise HTTPException(status_code=401, detail="Unauthorized MinIO webhook")

    payload = await request.json()
    startup_logger.info(
        "MinIO webhook payload received",
        extra={"payload_preview": str(payload)[:200]},
    )

    background.add_task(process_minio_event, payload)
    return {"status": "received"}


def _extract_records(payload):
    if isinstance(payload, dict):
        return payload.get("Records") or []
    if isinstance(payload, list):
        return payload
    return []


def process_minio_event(payload):
    """
    Handles create/delete events from MinIO.
    Skips derived artifacts under highlights/.
    Implements replace behavior for same object_key uploads.

    Important:
    - Only delete vectors by content_hash list returned by Postgres.
      Do NOT also delete by object_key, otherwise you can double-delete and log noise.
    - Treat some create events that appear with size=0 (multipart start) as ignorable.
    """
    records = _extract_records(payload)

    if not records:
        startup_logger.warning("MinIO event has no Records, skipping")
        return

    for r in records:
        event_name = r.get("eventName") or r.get("EventName") or ""
        if not event_name:
            startup_logger.info("Ignoring record without eventName")
            continue

        if "ObjectAccessed" in event_name:
            startup_logger.info("Ignoring access event", extra={"event": event_name})
            continue

        allowed_prefixes = ("s3:ObjectCreated:", "s3:ObjectRemoved:")
        if not event_name.startswith(allowed_prefixes):
            startup_logger.info("Ignoring non create/delete event", extra={"event": event_name})
            continue

        s3 = r.get("s3") or {}
        bucket = (s3.get("bucket") or {}).get("name")
        obj = s3.get("object") or {}

        object_key = obj.get("key")
        if not bucket or not object_key:
            startup_logger.warning("MinIO record missing bucket/object_key")
            continue

        object_key = unquote_plus(object_key)

        # Skip derived artifacts to prevent event loops
        if object_key.startswith(HIGHLIGHT_PREFIX):
            startup_logger.info(
                "Skipping derived artifact event",
                extra={"bucket": bucket, "object_key": object_key, "event": event_name},
            )
            continue

        etag = obj.get("eTag") or obj.get("etag") or obj.get("ETag") or ""
        sequencer = obj.get("sequencer") or ""
        size = obj.get("size")

        # Ignore certain create events during multipart where object may be 0 bytes / incomplete.
        # CompleteMultipartUpload will come later.
        if event_name == "s3:ObjectCreated:Put" and isinstance(size, int) and size == 0:
            startup_logger.info(
                "Ignoring zero-size put event (likely multipart start)",
                extra={"bucket": bucket, "object_key": object_key},
            )
            continue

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

                    content_hashes = delete_by_object_key(object_key) or []
                    if content_hashes:
                        delete_vectors(content_hashes)

                    # Do not double-delete by object_key unless you have a proven mismatch between payload and DB.
                    # If you still want it, keep it behind a flag.
                    if os.getenv("QDRANT_DELETE_BY_OBJECT_KEY", "0") == "1":
                        delete_vectors_by_object_key(object_key)

                    mark_event_done(event_id)
                    startup_logger.info("Delete done", extra={"deleted_chunks": len(content_hashes)})
                    last_err = None
                    break

                # CREATE / UPDATE EVENT (REPLACE)
                old_hashes = delete_by_object_key(object_key) or []
                if old_hashes:
                    delete_vectors(old_hashes)

                if os.getenv("QDRANT_DELETE_BY_OBJECT_KEY", "0") == "1":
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
    full = rag_answer(req.query, req.query)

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

    meta = full.get("metadata") or {}
    return {
        "answer": full.get("answer"),
        "confidence_score": full.get("confidence_score"),
        "confidence_label": full.get("confidence_label"),
        "confidence_reason": full.get("confidence_reason"),
        "citations": (full.get("citations") or [])[:3],
        "highlighted_pdf_url": full.get("highlighted_pdf_url"),
        "time_taken_seconds": meta.get("duration_seconds"),
        "n8n_response": n8n_response,
    }


@app.get("/admin/get_documents")
def list_documents():
    """
    Returns a list of files currently in MinIO.
    """
    try:
        ensure_bucket(MINIO_BUCKET)
        objects = raw_minio_client.list_objects(MINIO_BUCKET, recursive=True)

        documents = []
        for obj in objects:
            if obj.object_name.startswith(HIGHLIGHT_PREFIX):
                continue

            size_mb = f"{obj.size / 1024 / 1024:.2f} MB"
            ext = obj.object_name.split(".")[-1].upper() if "." in obj.object_name else "FILE"

            file_url = raw_minio_client.presigned_get_object(MINIO_BUCKET, obj.object_name)

            documents.append(
                {
                    "id": obj.object_name,
                    "name": obj.object_name,
                    "type": ext,
                    "size": size_mb,
                    "uploaded_at": obj.last_modified.isoformat() if obj.last_modified else "",
                    "status": "Indexed",
                    "file_url": file_url,
                }
            )

        return documents

    except Exception as e:
        logger.error("Failed to list documents", extra={"error": str(e)})
        raise HTTPException(status_code=500, detail="Failed to fetch document list")


@app.post("/admin/upload")
async def upload_documents(files: List[UploadFile] = File(...)):
    """
    Direct upload from UI to MinIO.
    Synchronously triggers process_minio_event so the file is indexed before returning.
    """
    uploaded = []

    for file in files:
        try:
            content = await file.read()
            file_size = len(content)

            result = raw_minio_client.put_object(
                MINIO_BUCKET,
                file.filename,
                io.BytesIO(content),
                length=file_size,
                content_type=file.content_type or "application/octet-stream",
            )

            logger.info("Uploaded file to MinIO", extra={"object_key": file.filename})

            synthetic_payload = {
                "Records": [
                    {
                        "eventName": "s3:ObjectCreated:Put",
                        "s3": {
                            "bucket": {"name": MINIO_BUCKET},
                            "object": {
                                "key": file.filename,
                                "eTag": getattr(result, "etag", None) or "manual-upload",
                                "size": file_size,
                            },
                        },
                    }
                ]
            }

            logger.info("Starting synchronous ingestion", extra={"object_key": file.filename})
            process_minio_event(synthetic_payload)

            uploaded.append(
                {
                    "id": file.filename,
                    "name": file.filename,
                    "status": "Indexed",
                    "size": f"{file_size / 1024 / 1024:.2f} MB",
                    "uploaded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                }
            )

        except Exception as e:
            logger.error("Upload/Ingest failed", extra={"object_key": file.filename, "error": str(e)})
            uploaded.append(
                {
                    "id": file.filename,
                    "name": file.filename,
                    "status": "Failed",
                    "error": str(e),
                }
            )

    return uploaded


@app.get("/admin/diagram-index/list")
def admin_list_diagram_index():
    """Debug: show all rows currently in diagram_index."""
    from metadata.db import _conn
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT document_name, page_number, diagram_types, equipment_tags, has_images, image_count
                FROM diagram_index
                ORDER BY document_name, page_number
            """)
            rows = cur.fetchall()
    return {
        "count": len(rows),
        "rows": [
            {
                "document_name": r[0],
                "page_number": r[1],
                "diagram_types": r[2],
                "equipment_tags": r[3],
                "has_images": r[4],
                "image_count": r[5],
            }
            for r in rows
        ]
    }


@app.post("/admin/clear-diagram-index")
def admin_clear_diagram_index():
    """Wipe the diagram_index table so a fresh reindex starts clean."""
    from metadata.postgres_client import init_diagram_index
    from metadata.db import _conn
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE diagram_index;")
    admin_logger.info("diagram_index table cleared")
    return {"status": "cleared", "table": "diagram_index"}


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



@app.get("/admin/self-check")
def self_check():
    checks = {}

    # MinIO
    try:
        raw_minio_client.bucket_exists(MINIO_BUCKET)
        checks["minio"] = "ok"
    except Exception as e:
        checks["minio"] = f"error: {e}"

    # Qdrant
    try:
        ensure_collection()
        checks["qdrant"] = "ok"
    except Exception as e:
        checks["qdrant"] = f"error: {e}"

    # Postgres
    try:
        init_metadata_table()
        checks["postgres"] = "ok"
    except Exception as e:
        checks["postgres"] = f"error: {e}"

    # Webhook auth sanity
    checks["webhook_token_present"] = bool(os.getenv("MINIO_WEBHOOK_TOKEN"))

    overall = "ok" if all(v == "ok" or v is True for v in checks.values()) else "degraded"

    return {
        "status": overall,
        "checks": checks
    }