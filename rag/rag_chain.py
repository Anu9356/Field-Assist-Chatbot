# rag/rag_chain.py
import os
import re
import time
from typing import Dict, Any, List, Optional

from api.logger import get_logger
from retrieval.retriever import hybrid_retrieve
from retrieval.reranker import rerank
from llm.grok_client import ask_grok
from metadata.postgres_client import fetch_metadata_by_hashes

from rag.citation_formatter import format_citations_frontend
from ingestion.minio_client import download_object, upload_file, presigned_get_url
from rag.pdf_highlighter import highlight_pdf_page

from config import (
    MINIO_BUCKET,
    RERANKER_TOP_K,
    RERANKER_MIN_SCORE,
    RERANKER_BATCH_SIZE,
)

logger = get_logger("rag.chain")

DEFAULT_RETRIEVAL_K = 20
DEFAULT_CONTEXT_MAX_CHARS = 12000
DEFAULT_NO_RESULTS_MESSAGE = "Insufficient information in the available documents."

HIGHLIGHT_PREFIX = os.getenv("HIGHLIGHT_PREFIX", "highlights/")
HIGHLIGHT_URL_EXPIRY = int(os.getenv("HIGHLIGHT_URL_EXPIRY_SECONDS", "3600"))


# ----------------------------
# Helpers: provenance + hygiene
# ----------------------------
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)

def _strip_urls(text: str) -> str:
    """Remove any external URLs from the model output (MinIO-only policy)."""
    return _URL_RE.sub("", text or "").strip()

def _bucket_matches(bucket: Optional[str]) -> bool:
    return (bucket or "").strip() == (MINIO_BUCKET or "").strip()

def _chunk_bucket_key(ch: dict) -> tuple[Optional[str], Optional[str]]:
    """
    Try to extract bucket/object_key from chunk payload or top-level keys.
    This depends on how you stored payloads in Qdrant.
    """
    p = ch.get("payload") or {}
    bucket = p.get("bucket") or ch.get("bucket")
    object_key = p.get("object_key") or p.get("doc_key") or ch.get("object_key") or ch.get("doc_key")
    return bucket, object_key

def _filter_chunks_minio_only(chunks: List[dict], metadata_map: Dict[str, dict]) -> List[dict]:
    """
    Enforce: only chunks that belong to MINIO_BUCKET.
    We prefer metadata evidence (Postgres) if present; fallback to chunk payload.
    """
    kept: List[dict] = []
    for ch in chunks or []:
        content_hash = (ch.get("payload", {}).get("content_hash") or ch.get("content_hash") or "").strip()
        meta = metadata_map.get(content_hash) if content_hash else None

        # Prefer verified metadata if available
        if meta:
            if _bucket_matches(meta.get("bucket")):
                kept.append(ch)
            continue

        # Fallback: use payload/top-level fields
        bucket, _ = _chunk_bucket_key(ch)
        if _bucket_matches(bucket):
            kept.append(ch)

    return kept

def _filter_sources_minio_only(sources: List[dict]) -> List[dict]:
    """
    Enforce: only citations that belong to MINIO_BUCKET and have an object_key/doc_name.
    """
    out: List[dict] = []
    for s in sources or []:
        bucket = s.get("bucket")
        doc_name = s.get("doc_name") or s.get("document_name")
        object_key = s.get("object_key") or doc_name  # in your Option-2 design doc_name==object_key

        if not _bucket_matches(bucket):
            continue
        if not object_key:
            continue

        # Normalize for consistency
        s = dict(s)
        s["object_key"] = object_key
        s["doc_name"] = doc_name or object_key
        out.append(s)

    return out

def _has_any_citations(answer: str) -> bool:
    return bool(re.search(r"\[\d+\]", answer or ""))


# ----------------------------
# Context building
# ----------------------------
def _build_context_with_refs(chunks: List[dict], max_chars: int) -> str:
    parts: List[str] = []
    total = 0
    idx = 1

    for ch in chunks:
        text = (ch.get("payload", {}).get("text") or ch.get("text") or "").strip()
        if not text:
            continue

        piece = f"{text}\n[{idx}]"

        if total + len(piece) > max_chars:
            remaining = max_chars - total
            if remaining > 200:
                truncated = text[: max(0, remaining - 10)]
                parts.append(f"{truncated}... [truncated]\n[{idx}]")
            break

        parts.append(piece)
        total += len(piece)
        idx += 1

    return "\n\n".join(parts)


# ----------------------------
# Highlighting (top source)
# ----------------------------
def _try_make_highlighted_pdf_for_top_source(sources: List[dict]) -> Optional[str]:
    if not sources:
        return None

    top = sources[0]
    bucket = top.get("bucket")
    object_key = top.get("object_key")
    page_number = top.get("page_number")
    fallback_url = top.get("file_url")

    # Must match MinIO policy
    if not _bucket_matches(bucket):
        return None

    # For highlighting, we need these
    if not bucket or not object_key or page_number in (None, "") or int(page_number) < 1:
        return fallback_url

    try:
        local_pdf = download_object(bucket, object_key)

        # Use preview_text as chunk text for matching
        chunk_text = top.get("preview_text") or ""
        out_pdf, hits = highlight_pdf_page(local_pdf, int(page_number), chunk_text)

        if hits <= 0:
            return fallback_url

        safe_name = os.path.basename(object_key).replace(" ", "_")
        highlight_key = f"{HIGHLIGHT_PREFIX}{safe_name}.highlighted.p{page_number}.pdf"

        upload_file(bucket, highlight_key, out_pdf, content_type="application/pdf")
        return presigned_get_url(bucket, highlight_key, expiry_seconds=HIGHLIGHT_URL_EXPIRY)

    except Exception:
        logger.exception("Failed to generate highlighted PDF")
        return fallback_url


# ----------------------------
# Confidence (NO extra LLM call)
# ----------------------------
def _heuristic_confidence(answer: str, sources: List[Dict[str, Any]]) -> float:
    """
    POC-friendly heuristic to avoid extra Groq calls (reduces 429 rate limits).

    Rules:
    - "Insufficient information..." => 0.10
    - No citations => 0.20
    - 1-2 sources + citations => 0.55
    - 3-4 sources + citations => 0.75
    - 5+ sources + citations => 0.85
    """
    ans = (answer or "").strip().lower()
    if ans.startswith("insufficient information"):
        return 0.10

    if not _has_any_citations(answer):
        return 0.20

    n = len(sources or [])
    if n <= 0:
        return 0.25
    if n <= 2:
        return 0.55
    if n <= 4:
        return 0.75
    return 0.85


# ----------------------------
# Main API
# ----------------------------
def rag_answer(query: str) -> Dict[str, Any]:
    start_total = time.perf_counter()

    result: Dict[str, Any] = {
        "answer": "",
        "confidence_score": 0.0,
        "sources": [],
        "highlighted_pdf_url": None,
        "metadata": {
            "status": "error",
            "retrieved": 0,
            "reranked": 0,
            "duration_seconds": 0.0,
        },
    }

    if not query or not query.strip():
        result["answer"] = "Please provide a question."
        result["metadata"]["status"] = "invalid_input"
        result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
        return result

    try:
        # 1) Retrieve
        t0 = time.perf_counter()
        candidates = hybrid_retrieve(query, limit=DEFAULT_RETRIEVAL_K)
        t_retrieve = time.perf_counter() - t0

        if not candidates:
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["metadata"]["status"] = "no_results"
            result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
            result["metadata"]["stage_times"] = {"retrieve": round(t_retrieve, 3)}
            return result

        # 2) Rerank
        t0 = time.perf_counter()
        top_chunks = rerank(
            query=query,
            chunks=candidates,
            top_k=RERANKER_TOP_K,
            min_score_threshold=RERANKER_MIN_SCORE,
            batch_size=RERANKER_BATCH_SIZE,
            return_scores=True,
        )
        t_rerank = time.perf_counter() - t0

        if not top_chunks:
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["metadata"]["status"] = "no_results_after_rerank"
            result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
            result["metadata"]["stage_times"] = {
                "retrieve": round(t_retrieve, 3),
                "rerank": round(t_rerank, 3),
            }
            return result

        # 3) Fetch metadata
        t0 = time.perf_counter()
        content_hashes = [
            ch.get("payload", {}).get("content_hash") or ch.get("content_hash")
            for ch in top_chunks
        ]
        content_hashes = [h for h in content_hashes if h]
        metadata_list = fetch_metadata_by_hashes(content_hashes) if content_hashes else []
        metadata_map = {m["content_hash"]: m for m in metadata_list}
        t_meta = time.perf_counter() - t0

        # 3.1) Enforce MinIO-only chunks (provenance)
        top_chunks = _filter_chunks_minio_only(top_chunks, metadata_map)
        if not top_chunks:
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["metadata"]["status"] = "no_results_after_provenance_filter"
            result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
            result["metadata"]["stage_times"] = {
                "retrieve": round(t_retrieve, 3),
                "rerank": round(t_rerank, 3),
                "metadata": round(t_meta, 3),
            }
            return result

        # 4) Context
        context = _build_context_with_refs(top_chunks, DEFAULT_CONTEXT_MAX_CHARS)
        if not context.strip():
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["metadata"]["status"] = "empty_context"
            result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
            result["metadata"]["stage_times"] = {
                "retrieve": round(t_retrieve, 3),
                "rerank": round(t_rerank, 3),
                "metadata": round(t_meta, 3),
            }
            return result

        # 5) Citations (frontend)
        raw_sources = format_citations_frontend(chunks=top_chunks, metadata_map=metadata_map)

        # 5.1) Enforce MinIO-only sources (provenance)
        sources = _filter_sources_minio_only(raw_sources)
        if not sources:
            # If we can't verify citations to MinIO docs, we must refuse.
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["metadata"]["status"] = "no_citations_after_provenance_filter"
            result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
            result["metadata"]["stage_times"] = {
                "retrieve": round(t_retrieve, 3),
                "rerank": round(t_rerank, 3),
                "metadata": round(t_meta, 3),
            }
            return result

        # 6) Generate answer (MinIO-only policy)
        t0 = time.perf_counter()
        prompt = f"""
You are a helpful technical assistant.

STRICT RULES (NON-NEGOTIABLE):
- Use ONLY the provided context (these are excerpts from MinIO manuals).
- Do NOT use outside knowledge.
- Do NOT mention or cite any websites, domains, or external URLs.
- Every factual sentence MUST end with citations like [1] or [2].
- Use multiple citations if needed: [1][2]
- If the answer is not clearly supported by the context, reply exactly:
Insufficient information in the available documents.

Context:
{context}

Question:
{query}
""".strip()

        # Keep temperature low for determinism (also helps reduce token bloat)
        answer = ask_grok(prompt=prompt, temperature=0.10)
        t_gen = time.perf_counter() - t0

        answer_clean = _strip_urls((answer or "").strip())

        # 6.1) Enforce: answer must have citations, else refuse
        if not answer_clean or answer_clean.lower().startswith("insufficient information"):
            answer_clean = "Insufficient information in the available documents."
        elif not _has_any_citations(answer_clean):
            answer_clean = "Insufficient information in the available documents."

        # 7) Confidence (heuristic; NO extra Groq call)
        confidence_score = _heuristic_confidence(answer_clean, sources)

        # 8) Highlighted PDF (top MinIO source)
        highlighted_url = _try_make_highlighted_pdf_for_top_source(sources)

        total_duration = time.perf_counter() - start_total

        result.update({
            "answer": answer_clean,
            "confidence_score": confidence_score,
            "sources": sources,
            "highlighted_pdf_url": highlighted_url,
            "metadata": {
                "status": "success",
                "retrieved": len(candidates),
                "reranked": len(top_chunks),
                "cited": len(sources),
                "context_chars": len(context),
                "duration_seconds": round(total_duration, 3),
                "stage_times": {
                    "retrieve": round(t_retrieve, 3),
                    "rerank": round(t_rerank, 3),
                    "metadata": round(t_meta, 3),
                    "generation": round(t_gen, 3),
                },
                "provenance": {
                    "minio_only": True,
                    "bucket": MINIO_BUCKET,
                },
            },
        })

        return result

    except Exception:
        logger.exception("RAG pipeline failed")
        result["answer"] = "Sorry, an error occurred while processing your question."
        result["confidence_score"] = 0.0
        result["metadata"]["status"] = "error"
        result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
        return result
