# api/main.py
import io
import logging
import os
import time
import json
from urllib.parse import unquote_plus
from typing import List, Optional, Dict, Any
import re
from datetime import datetime
from job_history.job_embedder import embed_job
from job_history.job_hasher import generate_job_hash  
from retrieval.job_vector_store import upsert_job_vectors
from retrieval.job_formatter import format_job_for_qdrant
import nltk
from fastapi import FastAPI, Request, HTTPException, BackgroundTasks, Query, UploadFile, File, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from pypdf import PdfReader, PdfWriter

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
    init_field_assist_schema,
    init_user_table,
    create_chat_session,
    list_active_sessions,
    list_user_sessions,
    list_guest_sessions,
    get_full_chat_history,
    delete_chat_session,
    search_chat_messages,
    update_chat_title,
    create_bookmark,
    list_bookmarks,
    delete_bookmark,
    init_diagram_index,               # EPIC-04: diagram index table
    init_historical_jobs_table,
    init_parts_schema,
    get_chat_session_status,
    init_discrepancy_table,
    create_discrepancy,
    list_discrepancies,
    get_discrepancy_by_id,
    update_discrepancy_status,
    init_notifications_table,
    create_notification,
    list_notifications,
    mark_notification_read
)

from rag.discrepancy_handler import analyze_discrepancy

from metadata.chat import (
    delete_chat_session,
    
)

from vectorstore.qdrant_client import (
    ensure_collection,
    delete_vectors,
    delete_vectors_by_object_key,
)

from rag.rag_chain import rag_answer,rag_answer_with_memory
from auth.dependencies import get_current_user, require_admin
from api.auth_routes import router as auth_router

from api.work_order_upload import router as admin_router

from api.historical_jobs_routes import router as historical_jobs_router




logging.basicConfig(level=logging.INFO)
startup_logger = logging.getLogger("startup")
admin_logger = get_logger("api.admin")
logger = get_logger("api.main")

HIGHLIGHT_PREFIX = os.getenv("HIGHLIGHT_PREFIX", "highlights/")

app = FastAPI(title="Field Assist RAG API", version="1.0.0")
app.include_router(auth_router)

app.include_router(admin_router)
app.include_router(historical_jobs_router)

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

class BookmarkCreateRequest(BaseModel):
    message_id: str

class ChatTitleUpdateRequest(BaseModel):
    title: str

class NewSessionRequest(BaseModel):
    user_id: Optional[str] = None
    title: Optional[str] = "New Chat"

class DiscrepancyRequest(BaseModel):
    session_id: Optional[str] = None
    work_order_id: Optional[str] = None
    description: str
    reality_details: Optional[str] = None
    plan_details: Optional[str] = None
    priority: Optional[str] = "Normal"

class DiscrepancyUpdate(BaseModel):
    status: str
    resolution_guidance: Optional[str] = None

@app.post("/chat/new")
def create_new_chat(title: Optional[str] = None, user=Depends(get_current_user)):
    """Create a new chat session for the current user/guest."""
    user_id = user.get("user_id")
    role = user.get("role")
    
    if role == "guest":
        session_id = create_chat_session(
            title=title or "New Chat",
            guest_id=str(user_id)
        )
    else:
        session_id = create_chat_session(
            title=title or "New Chat",
            user_id=int(user_id)
        )

    return {
        "session_id": session_id,
        "title":      title,
        "user_id":    user_id,
    }

# @app.post("/chat/{session_id}")
# def chat_with_memory(
#     session_id: str,
#     req: ChatRequest,
#     debug: bool = Query(False)
# ):
#     result = rag_answer_with_memory(req.query, session_id)

#     if debug:
#         return result
#     if debug:
#         return result

    # return {
    #     "answer": result.get("answer"),
    #     "confidence_score": result.get("confidence_score"),
    #     "confidence_label": result.get("confidence_label"),
    #     "confidence_reason": result.get("confidence_reason"),
    #     "citations": _dedup_citations((result.get("citations") or [])[:6])[:3],
    #     "visual": result.get("visual"),           # EPIC-04: diagram viewer data
    #     "conflicts": result.get("conflicts"),
    #     # "highlighted_pdf_url": result.get("highlighted_pdf_url"),
    #     "time_taken_seconds": (result.get("timing") or {}).get("total_s"),
    #     "metadata": result.get("metadata"),
    # }


@app.get("/chat/list")
def list_chats(user=Depends(get_current_user)):
    """List chat sessions for the current user/guest."""
    user_id = user.get("user_id")
    role = user.get("role")
    
    if role == "guest":
        sessions = list_guest_sessions(str(user_id))
    else:
        sessions = list_user_sessions(int(user_id))
    
    return sessions

@app.get("/chat/{session_id}/history")
def get_chat_history(session_id: str, user=Depends(get_current_user)):
    """Return session history normalized to the UI message shape."""
    history = get_full_chat_history(session_id)

    def _maybe_json(val):
        if isinstance(val, (dict, list)):
            return val
        if isinstance(val, str):
            try:
                return json.loads(val)
            except Exception:
                return val
        return val

    def _format_db_response(val: Any) -> str:
        if not val:
            return ""
        if isinstance(val, str):
            return val
        if isinstance(val, list):
            outputs = []
            for item in val:
                if isinstance(item, str):
                    outputs.append(item)
                elif isinstance(item, dict):
                    if isinstance(item.get("output"), str):
                        outputs.append(item.get("output"))
                    elif isinstance(item.get("message"), str):
                        outputs.append(item.get("message"))
                    elif isinstance(item.get("error"), str):
                        outputs.append(item.get("error"))
            return "\n\n".join([o for o in outputs if o])
        if isinstance(val, dict):
            if isinstance(val.get("output"), str):
                return val.get("output")
            if isinstance(val.get("message"), str):
                return val.get("message")
            if isinstance(val.get("error"), str):
                return val.get("error")
            return ""
        return str(val)

    def _format_citations(citations: Any, highlighted_pdf_url: Optional[str]):
        out = []
        if not isinstance(citations, list):
            return out
        for i, c in enumerate(citations):
            if not isinstance(c, dict):
                continue
            out.append({
                "id": str(c.get("index") or c.get("id") or i),
                "doc_name": c.get("document_name") or c.get("doc_name") or "Unknown",
                "page_number": c.get("page_number"),
                "preview_text": c.get("preview_text") or c.get("text"),
                "file_url": c.get("file_url") or highlighted_pdf_url,
            })
        return out

    messages = []
    for m in history:
        role = m.get("role")
        raw_content = m.get("content")
        parsed = _maybe_json(raw_content)

        if role == "assistant" and isinstance(parsed, dict):
            db_text = _format_db_response(parsed.get("db_response"))
            answer_text = parsed.get("answer") or ""
            combined = f"{db_text}\n\n{answer_text}" if db_text else answer_text

            citations_raw = parsed.get("citations") or parsed.get("sources") or []
            citations = _format_citations(citations_raw, parsed.get("highlighted_pdf_url"))

            # Best-effort analysis for UI (mirrors sendMessage behavior)
            analysis = None
            db_resp = parsed.get("db_response")
            if isinstance(db_resp, dict):
                analysis = (
                    db_resp.get("output")
                    or db_resp.get("answer")
                    or db_resp.get("text")
                    or db_resp.get("message")
                    or json.dumps(db_resp, indent=2)
                )
            elif isinstance(db_resp, list):
                analysis = _format_db_response(db_resp) or None
            elif isinstance(db_resp, str):
                analysis = db_resp

            messages.append({
                "id": m.get("id"),
                "role": "assistant",
                "content": combined,
                "created_at": m.get("created_at"),
                "citations": citations,
                "conflicts": parsed.get("conflicts"),
                "confidence_score": parsed.get("confidence_score"),
                "analysis": analysis,
                "visual": parsed.get("visual"),
                "comparison": parsed.get("comparison"),
            })
        else:
            messages.append({
                "id": m.get("id"),
                "role": role,
                "content": parsed if isinstance(parsed, str) else (raw_content or ""),
                "created_at": m.get("created_at"),
            })

    return {
        "session_id": session_id,
        "messages": messages
    }


def _parse_datetime(value: Optional[str]) -> Optional[datetime]:
    """Parse ISO-8601 datetime strings, supporting trailing 'Z'."""
    if not value:
        return None
    try:
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        return datetime.fromisoformat(value)
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Invalid date format. Use ISO 8601 like 2026-03-16T12:30:00Z",
        )


def _maybe_json_safe(val: Any) -> Any:
    if isinstance(val, (dict, list)):
        return val
    if isinstance(val, str):
        try:
            return json.loads(val)
        except Exception:
            return val
    return val

def _extract_text_for_summary(content: Any) -> str:
    parsed = _maybe_json_safe(content)
    if isinstance(parsed, dict):
        if parsed.get("answer"):
            return str(parsed["answer"])
        db_resp = parsed.get("db_response")
        if isinstance(db_resp, dict):
            return db_resp.get("output") or db_resp.get("answer") or db_resp.get("message") or ""
        elif isinstance(db_resp, str):
            return db_resp
        return parsed.get("content") or ""
    return str(parsed or "")

def _summary(text: Any, max_len: int = 160) -> str:
    """Create a short single-line summary for previews."""
    extracted = _extract_text_for_summary(text)
    txt = (extracted or "").strip().replace("\n", " ")
    if len(txt) <= max_len:
        return txt
    return txt[: max_len - 1].rstrip() + "…"


def _deep_link(session_id: str, message_id: str) -> str:
    """Build a deep link to a specific message within a chat."""
    return f"/chat?session_id={session_id}#message-{message_id}"


def _auto_title(query: str, answer: str, max_len: int = 12) -> str:
    """Generate a compact title from the initial query/answer."""
    q = re.sub(r"\s+", " ", (query or "").strip())
    a = re.sub(r"\s+", " ", (answer or "").strip())
    if not q:
        return "New Chat"
    q_words = q.split()[:6]
    a_words = a.split()[:6]
    title = " ".join(q_words)
    if a_words:
        title = f"{title} - {' '.join(a_words)}"
    if len(title) > max_len:
        title = title[: max_len - 3].rstrip() + "..."
    return title


def _safe_user_id(user) -> Dict[str, Optional[str]]:
    """Normalize user identity into user_id/guest_id fields."""
    user_id = user.get("user_id")
    role = user.get("role")
    out = {"role": role, "user_id": None, "guest_id": None}
    if role == "guest":
        out["guest_id"] = str(user_id)
        return out
    try:
        out["user_id"] = int(user_id)
    except Exception:
        out["guest_id"] = str(user_id)
    return out


@app.delete("/chat/{session_id}")
def delete_chat(session_id: str, user=Depends(get_current_user)):
    """Delete a chat session owned by the current user/guest."""
    ident = _safe_user_id(user)
    if ident["role"] == "guest" or ident["user_id"] is None:
        deleted = delete_chat_session(session_id, guest_id=ident["guest_id"])
    else:
        deleted = delete_chat_session(session_id, user_id=ident["user_id"])
    # Fallback: try alternate owner match if role/user_id mismatch
    if not deleted and ident["guest_id"] and ident["user_id"] is None:
        try:
            alt_user_id = int(ident["guest_id"])
            deleted = delete_chat_session(session_id, user_id=alt_user_id)
        except Exception:
            pass
    if not deleted and ident["user_id"] is not None:
        deleted = delete_chat_session(session_id, guest_id=str(ident["user_id"]))
    if not deleted:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return {"status": "deleted", "session_id": session_id}


@app.patch("/chat/{session_id}/title")
def update_chat_title_endpoint(
    session_id: str,
    req: ChatTitleUpdateRequest,
    user=Depends(get_current_user),
):
    """Update a chat session title after validation and ownership checks."""
    title = (req.title or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="Title cannot be empty")
    if len(title) > 120:
        raise HTTPException(status_code=400, detail="Title too long (max 120 chars)")

    ident = _safe_user_id(user)
    if ident["role"] == "guest" or ident["user_id"] is None:
        updated = update_chat_title(session_id, title, guest_id=ident["guest_id"])
    else:
        updated = update_chat_title(session_id, title, user_id=ident["user_id"])
    if not updated and ident["guest_id"] and ident["user_id"] is None:
        try:
            alt_user_id = int(ident["guest_id"])
            updated = update_chat_title(session_id, title, user_id=alt_user_id)
        except Exception:
            pass
    if not updated and ident["user_id"] is not None:
        updated = update_chat_title(session_id, title, guest_id=str(ident["user_id"]))

    if not updated:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return {"status": "updated", "session_id": session_id, "title": title}


@app.get("/chat/search")
def search_chat_history(
    query: Optional[str] = Query(None, description="Keyword query"),
    start_date: Optional[str] = Query(None, description="ISO 8601 start datetime"),
    end_date: Optional[str] = Query(None, description="ISO 8601 end datetime"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user=Depends(get_current_user),
):
    """Search chat messages by keyword and optional time range."""
    if not query and not start_date and not end_date:
        return {"results": [], "count": 0}

    start_dt = _parse_datetime(start_date)
    end_dt = _parse_datetime(end_date)
    if start_dt and end_dt and start_dt > end_dt:
        raise HTTPException(status_code=400, detail="start_date must be <= end_date")

    user_id = user.get("user_id")
    role = user.get("role")
    if role == "guest":
        rows = search_chat_messages(
            guest_id=str(user_id),
            query=query,
            start_date=start_dt,
            end_date=end_dt,
            limit=limit,
            offset=offset,
        )
    else:
        rows = search_chat_messages(
            user_id=int(user_id),
            query=query,
            start_date=start_dt,
            end_date=end_dt,
            limit=limit,
            offset=offset,
        )

    results = [
        {
            "message_id": r.get("message_id"),
            "session_id": r.get("session_id"),
            "session_title": r.get("session_title"),
            "role": r.get("role"),
            "content": _maybe_json_safe(r.get("content")),
            "created_at": r.get("created_at"),
            "summary": _summary(r.get("content") or ""),
            "deep_link": _deep_link(r.get("session_id"), r.get("message_id")),
        }
        for r in rows
    ]
    return {"results": results, "count": len(results)}


@app.post("/chat/{session_id}/bookmark")
def create_bookmark_for_message(
    session_id: str,
    req: BookmarkCreateRequest,
    user=Depends(get_current_user),
):
    """Create a bookmark for a specific message."""
    user_id = user.get("user_id")
    role = user.get("role")
    try:
        if role == "guest":
            result = create_bookmark(
                session_id=session_id,
                message_id=req.message_id,
                guest_id=str(user_id),
            )
        else:
            result = create_bookmark(
                session_id=session_id,
                message_id=req.message_id,
                user_id=int(user_id),
            )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    msg = result.get("message") or {}
    message_id = msg.get("id") or req.message_id
    return {
        "bookmark_id": result.get("bookmark_id"),
        "session_id": session_id,
        "message_id": message_id,
        "summary": _summary(msg.get("content") or ""),
        "full_content": _maybe_json_safe(msg.get("content") or ""),
        "deep_link": _deep_link(session_id, message_id),
        "created_at": result.get("created_at"),
    }


@app.get("/chat/bookmarks")
def get_bookmarks(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user=Depends(get_current_user),
):
    """List bookmarks for the current user/guest."""
    user_id = user.get("user_id")
    role = user.get("role")
    if role == "guest":
        rows = list_bookmarks(guest_id=str(user_id), limit=limit, offset=offset)
    else:
        rows = list_bookmarks(user_id=int(user_id), limit=limit, offset=offset)

    results = [
        {
            "bookmark_id": r.get("bookmark_id"),
            "session_id": r.get("session_id"),
            "session_title": r.get("session_title"),
            "message_id": r.get("message_id"),
            "message_created_at": r.get("message_created_at"),
            "bookmarked_at": r.get("bookmarked_at"),
            "summary": _summary(r.get("content") or ""),
            "full_content": _maybe_json_safe(r.get("content") or ""),
            "deep_link": _deep_link(r.get("session_id"), r.get("message_id")),
        }
        for r in rows
    ]
    return {"results": results, "count": len(results)}


@app.delete("/chat/bookmarks/{bookmark_id}")
def remove_bookmark(bookmark_id: str, user=Depends(get_current_user)):
    """Delete a bookmark by id for the current user/guest."""
    user_id = user.get("user_id")
    role = user.get("role")
    if role == "guest":
        deleted = delete_bookmark(bookmark_id, guest_id=str(user_id))
    else:
        deleted = delete_bookmark(bookmark_id, user_id=int(user_id))
    if not deleted:
        raise HTTPException(status_code=404, detail="Bookmark not found")
    return {"status": "deleted", "bookmark_id": bookmark_id}


# --- DISCREPANCIES ---

@app.post("/discrepancy")
async def report_discrepancy(req: DiscrepancyRequest, user=Depends(get_current_user)):
    """Analyze and store a field discrepancy report, then notify admins."""
    user_id = user.get("user_id")
    if user_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")

    # 1. AI Analysis
    analysis_result = analyze_discrepancy(
        description=req.description,
        reality_details=req.reality_details,
        plan_details=req.plan_details,
        session_id=req.session_id
    )

    # 2. Store in DB
    discrepancy_id = create_discrepancy(
        session_id=req.session_id,
        work_order_id=req.work_order_id,
        technician_id=int(user_id),
        description=req.description,
        reality_details=req.reality_details,
        plan_details=req.plan_details,
        priority=analysis_result.get("priority", req.priority),
        resolution_guidance=analysis_result.get("guidance")
    )

    # 3. If AI suggests escalation, update status
    is_escalated = analysis_result.get("should_escalate")
    if is_escalated:
        update_discrepancy_status(discrepancy_id, "Escalated")

    # 4. Notify Admins
    try:
        create_notification(
            message=f"New discrepancy reported by technician {user_id}." + (f" Auto-escalated." if is_escalated else ""),
            discrepancy_id=str(discrepancy_id),
            recipient_role="admin"
        )
    except Exception as e:
        logger.error(f"Failed to create admin notification: {e}")

    return {
        "discrepancy_id": discrepancy_id,
        "analysis": analysis_result.get("analysis"),
        "guidance": analysis_result.get("guidance"),
        "status": "Escalated" if analysis_result.get("should_escalate") else "Open",
        "priority": analysis_result.get("priority", req.priority)
    }

@app.get("/discrepancies")
def get_all_discrepancies(
    status: Optional[str] = Query(None),
    work_order_id: Optional[str] = Query(None),
    limit: int = Query(50, ge=1),
    offset: int = Query(0, ge=0),
    user=Depends(require_admin)
):
    """Admin-only list of discrepancies with optional filters."""
    results = list_discrepancies(limit=limit, offset=offset, status=status, work_order_id=work_order_id)
    return {"results": results, "count": len(results)}

@app.get("/discrepancy/{discrepancy_id}")
def get_discrepancy(discrepancy_id: str, user=Depends(get_current_user)):
    """Fetch a specific discrepancy by id."""
    disc = get_discrepancy_by_id(discrepancy_id)
    if not disc:
        raise HTTPException(status_code=404, detail="Discrepancy not found")
    return disc

@app.patch("/discrepancy/{discrepancy_id}")
def update_discrepancy(
    discrepancy_id: str,
    req: DiscrepancyUpdate,
    user=Depends(require_admin)
):
    """Admin-only update of discrepancy status and guidance."""
    updated = update_discrepancy_status(
        discrepancy_id=discrepancy_id,
        status=req.status,
        resolution_guidance=req.resolution_guidance
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Discrepancy not found")
        
    # Notify original technician
    try:
        disc = get_discrepancy_by_id(discrepancy_id)
        if disc and disc.get("technician_id"):
            create_notification(
                message=f"Admin updated your discrepancy status to {req.status}.",
                discrepancy_id=discrepancy_id,
                recipient_id=int(disc["technician_id"])
            )
    except Exception as e:
        logger.error(f"Failed to create technician notification: {e}")
        
    return {"status": "updated", "id": discrepancy_id}


@app.get("/notifications")
def get_notifications(
    limit: int = Query(50, ge=1),
    offset: int = Query(0, ge=0),
    user=Depends(get_current_user)
):
    """Return notifications for the current user."""
    user_id = user.get("user_id")
    role = user.get("role")
    if user_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
        
    results = list_notifications(limit=limit, offset=offset, recipient_id=int(user_id), role=role)
    return {"results": results, "count": len(results)}

@app.patch("/notifications/{notification_id}/read")
def read_notification(notification_id: str, user=Depends(get_current_user)):
    """Mark a notification as read."""
    user_id = user.get("user_id")
    if user_id is None:
        raise HTTPException(status_code=401, detail="Authentication required")
        
    updated = mark_notification_read(notification_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"status": "updated", "id": notification_id}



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
    """Initialize DB schemas, collections, and MinIO bucket at startup."""
    startup_logger.info("Starting application initialization")
    ensure_nltk_nonfatal()
    init_metadata_table()
    init_event_tables()
    init_extended_schema()
    init_user_table()
    init_field_assist_schema()
    init_historical_jobs_table()
    init_discrepancy_table()
    init_notifications_table()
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
    """Simple liveness probe."""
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
    """Validate the MinIO webhook auth header against the expected token."""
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
    """Normalize MinIO webhook payload into a list of S3 records."""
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

@app.post("/query/{session_id}")
def query_rag(
    session_id: str,
    req: QueryRequest,
    user=Depends(get_current_user),
    debug: bool = Query(False, description="Return full response when true")
):
    """Run the RAG pipeline for a session and return UI-ready response fields."""
    user_id = user.get("user_id")
    session_status = (get_chat_session_status(session_id) or "").lower()
    if session_status in {"completed", "escalated", "closed"}:
        raise HTTPException(
            status_code=403,
            detail="This chat session is read-only. Start a new chat to continue."
        )
    full = rag_answer_with_memory(req.query, session_id, str(user_id) if user_id is not None else None)

    n8n_payload = {
        "name_of_technician": user.get("name"),
        "technician_id": user.get("user_id"),
        # "task_id": "TASK1",
        "session_id": session_id,
        # "task_name": "handling sf6 gas",
        # "task_description": "this task contains handling the sf6 gas and the corresponding equipment by going to the location",
        "location": "Pune",
        "user_email": user.get("email"),
        "user_role": user.get("role"),

        "query": req.query,
        "answer": full.get("answer"),
        "db_response": full.get("db_response"),

        "confidence_score": full.get("confidence_score", 0),
        "confidence_label": full.get("confidence_label", "LOW"),
        "confidence_reason": full.get("confidence_reason", ""),

        "citations": full.get("citations", []),
        "highlighted_pdf_url": full.get("highlighted_pdf_url"),
        "time_taken_seconds": (
            (full.get("timing") or {}).get("total_s")
        )
    }

    try:
        n8n_response = send_to_n8n(n8n_payload)

    except Exception as e:
        logger.error("Failed to send request to n8n", extra={"error": str(e)})
        n8n_response = None

    # Auto-title new chats (only if still default)
    try:
        ident = _safe_user_id(user)
        title = _auto_title(req.query, full.get("answer", ""))
        if ident["role"] == "guest" or ident["user_id"] is None:
            update_chat_title(
                session_id=session_id,
                title=title,
                guest_id=ident["guest_id"],
                only_if_default=True,
            )
        else:
            update_chat_title(
                session_id=session_id,
                title=title,
                user_id=ident["user_id"],
                only_if_default=True,
            )
    except Exception:
        logger.exception("Failed to auto-title chat session", extra={"session_id": session_id})

    if debug:
        return full

    timing = full.get("timing") or {}
    return {
        "answer": full.get("answer"),
        "db_response": full.get("db_response"),
        "confidence_score": full.get("confidence_score"),
        "confidence_label": full.get("confidence_label"),
        "confidence_reason": full.get("confidence_reason"),
        "citations": (full.get("citations") or [])[:3],
        "highlighted_pdf_url": full.get("highlighted_pdf_url"),
        "time_taken_seconds": timing.get("total_s"),
        "n8n_response": n8n_response,
        "visual": full.get("visual"),
        "comparison": full.get("comparison"),
    }


def require_admin(user=Depends(get_current_user)):
    """Guard dependency that enforces admin access."""
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


@app.get("/admin/get_documents")
def list_documents(user=Depends(require_admin)):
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
async def upload_documents(files: List[UploadFile] = File(...), user=Depends(require_admin)):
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
def admin_reindex(prefix: Optional[str] = None, limit: Optional[int] = None, user=Depends(require_admin)):
    """Reindex documents from MinIO, optionally filtered by prefix/limit."""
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
    user=Depends(require_admin)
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
        """Delete vectors for given content hashes and object key."""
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
    user=Depends(require_admin)
):
    """Re-ingest a single document key and refresh vectors."""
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
def self_check(user=Depends(require_admin)):
    """Run a lightweight health check of MinIO, Qdrant, and Postgres."""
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
