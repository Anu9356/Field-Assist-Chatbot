# rag/rag_chain.py - FULL CORRECTED VERSION (no emojis)

import os
import re
import time
from typing import Dict, Any, List, Optional, Tuple

from minio.error import S3Error

from api.logger import get_logger
from retrieval.retriever import hybrid_retrieve
from retrieval.reranker import rerank
from llm.grok_client import ask_grok, ask_grok_json
from metadata.postgres_client import fetch_metadata_by_hashes, keyword_search_chunks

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

DEFAULT_RETRIEVAL_K = 40
DEFAULT_CONTEXT_MAX_CHARS = 20000
DEFAULT_NO_RESULTS_MESSAGE = "Insufficient information in the available documents."

ENABLE_PG_KEYWORD_FALLBACK = os.getenv("ENABLE_PG_KEYWORD_FALLBACK", "true").lower() in ("true", "1", "yes", "on")
PG_KEYWORD_LIMIT = int(os.getenv("PG_KEYWORD_LIMIT", "40"))

HIGHLIGHT_PREFIX = os.getenv("HIGHLIGHT_PREFIX", "highlights/")
HIGHLIGHT_URL_EXPIRY = int(os.getenv("HIGHLIGHT_URL_EXPIRY_SECONDS", "3600"))

MIN_CITATION_COVERAGE = float(os.getenv("MIN_CITATION_COVERAGE", "0.60"))

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def _strip_urls(text: str) -> str:
    return _URL_RE.sub("", text or "").strip()


def _bucket_matches(bucket: Optional[str]) -> bool:
    return (bucket or "").strip() == (MINIO_BUCKET or "").strip()


def _chunk_bucket_key(ch: dict) -> Tuple[Optional[str], Optional[str]]:
    p = ch.get("payload") or {}
    bucket = p.get("bucket") or ch.get("bucket")
    object_key = p.get("object_key") or p.get("doc_key") or ch.get("object_key") or ch.get("doc_key")
    return bucket, object_key


def _filter_chunks_minio_only(chunks: List[dict], metadata_map: Dict[str, dict]) -> List[dict]:
    kept: List[dict] = []
    for ch in chunks or []:
        content_hash = (ch.get("payload", {}).get("content_hash") or ch.get("content_hash") or "").strip()
        meta = metadata_map.get(content_hash) if content_hash else None
        if meta:
            if _bucket_matches(meta.get("bucket")):
                kept.append(ch)
            continue

        bucket, _ = _chunk_bucket_key(ch)
        if _bucket_matches(bucket):
            kept.append(ch)

    return kept


def _filter_sources_minio_only(sources: List[dict]) -> List[dict]:
    out: List[dict] = []
    for s in sources or []:
        bucket = s.get("bucket")
        doc_name = s.get("doc_name") or s.get("document_name")
        object_key = s.get("object_key") or doc_name

        if not _bucket_matches(bucket):
            continue
        if not object_key:
            continue

        s2 = dict(s)
        s2["object_key"] = object_key
        s2["doc_name"] = doc_name or object_key
        out.append(s2)

    return out


def _has_any_citations(answer: str) -> bool:
    return bool(re.search(r"\[\d+\]", answer or ""))


def _citation_coverage(answer: str) -> float:
    txt = (answer or "").strip()
    if not txt:
        return 0.0

    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", txt) if s.strip()]
    if not sents:
        return 0.0

    cited = 0
    for s in sents:
        if re.search(r"\[\d+\]\s*([\"']\s*)?$", s):
            cited += 1

    return cited / max(1, len(sents))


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


def _pg_rows_to_chunks(rows: List[dict]) -> List[dict]:
    out: List[dict] = []
    for r in rows or []:
        text = (r.get("chunk_text") or "").strip()
        if not text:
            continue
        out.append(
            {
                "payload": {
                    "text": text,
                    "content_hash": r.get("content_hash"),
                    "bucket": r.get("bucket"),
                    "object_key": r.get("object_key"),
                    "page_number": r.get("page_number"),
                    "section_title": r.get("section_title"),
                    "source": "postgres_fts",
                },
                "content_hash": r.get("content_hash"),
            }
        )
    return out


def _try_make_highlighted_pdf_for_top_source(sources: List[dict]) -> Optional[str]:
    if not sources:
        return None

    top = sources[0]
    bucket = top.get("bucket")
    object_key = top.get("object_key")
    page_number = top.get("page_number")
    fallback_url = top.get("file_url")

    if not _bucket_matches(bucket):
        return None

    if not bucket or not object_key or page_number in (None, ""):
        return fallback_url

    try:
        pn = int(page_number)
        if pn < 1:
            return fallback_url
    except Exception:
        return fallback_url

    try:
        local_pdf = download_object(bucket, object_key)
        chunk_text = top.get("preview_text") or ""
        out_pdf, hits = highlight_pdf_page(local_pdf, pn, chunk_text)

        if hits <= 0:
            return fallback_url

        safe_name = os.path.basename(object_key).replace(" ", "_")
        highlight_key = f"{HIGHLIGHT_PREFIX}{safe_name}.highlighted.p{pn}.pdf"
        upload_file(bucket, highlight_key, out_pdf, content_type="application/pdf")
        return presigned_get_url(bucket, highlight_key, expiry_seconds=HIGHLIGHT_URL_EXPIRY)

    except S3Error as e:
        if getattr(e, "code", "") == "NoSuchKey":
            logger.warning("Highlight skipped", extra={"bucket": bucket, "object_key": object_key})
            return fallback_url
        logger.exception("Highlight failed")
        return fallback_url
    except Exception:
        logger.exception("Failed to generate highlighted PDF")
        return fallback_url


def _heuristic_confidence(answer: str, sources: List[Dict[str, Any]]) -> Tuple[float, str, str]:
    ans_raw = (answer or "").strip()
    ans = ans_raw.lower()

    if not ans_raw:
        return 0.10, "LOW", "LLM returned empty response."
    if ans.startswith("insufficient information"):
        return 0.10, "LOW", "Insufficient information."
    if len(ans_raw) < 20:
        return 0.35, "LOW", "Answer is very brief."
    if not _has_any_citations(ans_raw):
        return 0.40, "LOW", "Answer lacks citations."

    cov = _citation_coverage(ans_raw)
    if cov < MIN_CITATION_COVERAGE:
        return 0.35, "LOW", f"Citation coverage too low ({cov:.0%})."

    n = len(sources or [])
    if n <= 0:
        return 0.40, "LOW", "No sources."
    elif n <= 2:
        return 0.65, "MEDIUM", "Supported by 1-2 sources."
    elif n <= 4:
        return 0.75, "MEDIUM", "Supported by 3-4 sources."
    else:
        return 0.85, "HIGH", "Supported by 5+ sources."


def _build_strict_prompt(query: str, context: str) -> str:
    return f"""
You answer questions about technical equipment manuals using ONLY the context provided.

Rules (must follow):
1) Use ONLY the context. Do NOT guess or invent details.
2) If the context does not contain the requested information, reply EXACTLY with: "{DEFAULT_NO_RESULTS_MESSAGE}"
3) Every factual sentence MUST end with a citation like [1] or [2].
4) Do NOT add a separate reference list at the end. Use inline citations only.
5) Keep the answer concise and factual.

Context:
{context}

Question: {query}

Answer:
""".strip()


def _is_capacity_question(query: str) -> bool:
    q = (query or "").lower()
    return any(
        k in q
        for k in (
            "capacity",
            "rating",
            "rated",
            "mva",
            "kva",
            "transformer capacity",
            "transformer rating",
        )
    )


def _extract_capacity_json(context: str, query: str) -> Dict[str, Any]:
    """
    Deterministic JSON extraction for transformer capacity/rating.
    We do not trust the model to pick the correct citation ref for page mapping.
    We will compute the best ref by matching cap_str to chunk text.
    """
    prompt = f"""
You MUST use ONLY the context below.

Task:
Extract transformer capacity/rating from the context, if present.
Look for patterns like:
- "Transformer Capacity: 2 x 250 MVA"
- "Rated power: ... MVA"
- "kVA", "MVA", "rated capacity", "rating", "nameplate"

Rules:
- Do NOT guess or invent values.
- If not explicitly present, return capacity=null.
- citation_ref MUST be one of the chunk refs like "[1]" "[2]" that supports the extracted value; otherwise null.

Return ONLY a JSON object with exactly these keys:
{{
  "capacity": string|null,
  "unit": string|null,
  "citation_ref": string|null
}}

Context:
{context}

Question: {query}
""".strip()

    return ask_grok_json(prompt=prompt, temperature=0.0, max_tokens=220)


def _normalize_text(s: str) -> str:
    s = (s or "").lower()
    s = s.replace("×", "x")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _best_ref_for_capacity(cap_str: str, top_chunks: List[dict]) -> Optional[int]:
    """
    Returns 1-based ref index [n] for the chunk that most likely contains the capacity text.
    """
    cap_norm = _normalize_text(cap_str)
    if not cap_norm:
        return None

    tokens = re.findall(r"\d+|mva|kva", cap_norm)

    best_i: Optional[int] = None
    best_score = -1

    for i, ch in enumerate(top_chunks or [], start=1):
        txt = (ch.get("payload", {}).get("text") or ch.get("text") or "")
        tnorm = _normalize_text(txt)
        if not tnorm:
            continue

        score = 0
        if cap_norm in tnorm:
            score += 10

        for tok in tokens:
            if tok in tnorm:
                score += 2

        if "transformer" in tnorm:
            score += 1

        if score > best_score:
            best_score = score
            best_i = i

    return best_i if best_score >= 4 else None


def _page_for_ref(ref_index: int, top_chunks: List[dict], metadata_map: Dict[str, dict]) -> Optional[int]:
    """
    ref_index is 1-based (like [1]).
    Reads page_number from chunk payload first, then metadata_map by content_hash.
    """
    idx0 = ref_index - 1
    if idx0 < 0 or idx0 >= len(top_chunks):
        return None

    ch = top_chunks[idx0]
    payload = ch.get("payload") or {}

    pn = payload.get("page_number")
    if pn is None:
        content_hash = (payload.get("content_hash") or ch.get("content_hash") or "").strip()
        if content_hash and content_hash in metadata_map:
            pn = metadata_map[content_hash].get("page_number")

    try:
        return int(pn) if pn is not None else None
    except Exception:
        return None


def rag_answer(query: str) -> Dict[str, Any]:
    start_total = time.perf_counter()

    result: Dict[str, Any] = {
        "answer": "",
        "confidence_score": 0.0,
        "confidence_label": "LOW",
        "confidence_reason": "",
        "sources": [],
        "highlighted_pdf_url": None,
        "metadata": {"status": "error", "retrieved": 0, "reranked": 0, "duration_seconds": 0.0},
    }

    if not query or not query.strip():
        result["answer"] = "Please provide a question."
        result["metadata"]["status"] = "invalid_input"
        result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
        return result

    try:
        t0 = time.perf_counter()
        original_query = query.strip()

        if _is_capacity_question(original_query):
            expanded_query = original_query + " transformer rating rated power MVA kVA nameplate"
        else:
            expanded_query = original_query

        candidates = hybrid_retrieve(expanded_query, limit=DEFAULT_RETRIEVAL_K)

        if ENABLE_PG_KEYWORD_FALLBACK:
            try:
                pg_rows = keyword_search_chunks(query=expanded_query, limit=PG_KEYWORD_LIMIT)
                pg_chunks = _pg_rows_to_chunks(pg_rows)

                seen = set()
                merged: List[dict] = []

                for ch in (candidates or []):
                    h = (ch.get("payload", {}).get("content_hash") or ch.get("content_hash") or "").strip()
                    if h:
                        seen.add(h)
                    merged.append(ch)

                for ch in pg_chunks:
                    h = (ch.get("payload", {}).get("content_hash") or ch.get("content_hash") or "").strip()
                    if h and h in seen:
                        continue
                    if h:
                        seen.add(h)
                    merged.append(ch)

                candidates = merged
                logger.info("Merged Postgres keyword fallback", extra={"pg_rows": len(pg_rows or [])})
            except Exception:
                logger.warning("Postgres keyword fallback failed", exc_info=True)

        t_retrieve = time.perf_counter() - t0

        if not candidates:
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["confidence_label"] = "LOW"
            result["confidence_reason"] = "No candidates."
            result["metadata"]["status"] = "no_results"
            result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
            return result

        t0 = time.perf_counter()
        top_chunks = rerank(
            query=expanded_query,
            chunks=candidates,
            top_k=RERANKER_TOP_K,
            min_score_threshold=RERANKER_MIN_SCORE,
            batch_size=RERANKER_BATCH_SIZE,
            return_scores=True,
        )
        t_rerank = time.perf_counter() - t0

        if not top_chunks:
            logger.warning(
                "Reranker returned 0; falling back to unreranked candidates",
                extra={"candidates": len(candidates or []), "top_k": RERANKER_TOP_K, "min_score": RERANKER_MIN_SCORE},
            )
            top_chunks = candidates[: min(len(candidates), RERANKER_TOP_K)]

        logger.info(
            "Rerank summary",
            extra={
                "candidates": len(candidates or []),
                "top_chunks": len(top_chunks or []),
                "min_score": RERANKER_MIN_SCORE,
                "top_k": RERANKER_TOP_K,
            },
        )

        if not top_chunks:
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["confidence_label"] = "LOW"
            result["confidence_reason"] = "No results after reranking."
            result["metadata"]["status"] = "no_results_after_rerank"
            result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
            return result

        t0 = time.perf_counter()
        content_hashes = [ch.get("payload", {}).get("content_hash") or ch.get("content_hash") for ch in top_chunks]
        content_hashes = [h for h in content_hashes if h]
        metadata_list = fetch_metadata_by_hashes(content_hashes) if content_hashes else []
        metadata_map = {m["content_hash"]: m for m in metadata_list}
        t_meta = time.perf_counter() - t0

        top_chunks = _filter_chunks_minio_only(top_chunks, metadata_map)
        if not top_chunks:
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["confidence_label"] = "LOW"
            result["confidence_reason"] = "No results after filter."
            result["metadata"]["status"] = "no_results_after_filter"
            result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
            return result

        context = _build_context_with_refs(top_chunks, DEFAULT_CONTEXT_MAX_CHARS)
        logger.info("Context built", extra={"context_length": len(context)})

        if not context.strip():
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["confidence_label"] = "LOW"
            result["confidence_reason"] = "Empty context."
            result["metadata"]["status"] = "empty_context"
            result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
            return result

        raw_sources = format_citations_frontend(chunks=top_chunks, metadata_map=metadata_map)
        sources = _filter_sources_minio_only(raw_sources)

        if not sources:
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["confidence_label"] = "LOW"
            result["confidence_reason"] = "No valid citations."
            result["metadata"]["status"] = "no_citations"
            result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
            return result

        t0 = time.perf_counter()
        answer_clean = DEFAULT_NO_RESULTS_MESSAGE
        cov = 0.0

        if _is_capacity_question(original_query):
            data = _extract_capacity_json(context=context, query=expanded_query)

            cap = (data or {}).get("capacity")
            unit = (data or {}).get("unit")
            cite_ref = (data or {}).get("citation_ref")

            if isinstance(cite_ref, str):
                cite_ref = cite_ref.strip()
            if not (isinstance(cite_ref, str) and re.fullmatch(r"\[\d+\]", cite_ref)):
                cite_ref = None

            if not cap:
                answer_clean = DEFAULT_NO_RESULTS_MESSAGE
            else:
                cap_str = str(cap).strip()
                unit_str = str(unit).strip() if unit else ""

                if unit_str and unit_str.lower() not in cap_str.lower():
                    cap_str = f"{cap_str} {unit_str}"

                best_ref = _best_ref_for_capacity(cap_str, top_chunks)

                if best_ref is not None:
                    final_ref = f"[{best_ref}]"
                    page_num = _page_for_ref(best_ref, top_chunks, metadata_map)
                else:
                    final_ref = None
                    page_num = None
                    if cite_ref:
                        m = re.fullmatch(r"\[(\d+)\]", cite_ref)
                        if m:
                            ref_i = int(m.group(1))
                            final_ref = cite_ref
                            page_num = _page_for_ref(ref_i, top_chunks, metadata_map)

                if page_num is not None:
                    answer_clean = f"Transformer capacity: {cap_str} (page {page_num}) {final_ref or ''}".strip()
                else:
                    answer_clean = f"Transformer capacity: {cap_str} {final_ref or ''}".strip()

        else:
            prompt = _build_strict_prompt(query=original_query, context=context)
            answer = ask_grok(prompt=prompt, temperature=0.0, max_tokens=800)
            raw_answer = (answer or "").strip()
            answer_clean = _strip_urls(raw_answer)

            if not answer_clean or len(answer_clean.strip()) < 10:
                answer_clean = DEFAULT_NO_RESULTS_MESSAGE

            cov = _citation_coverage(answer_clean)
            if answer_clean != DEFAULT_NO_RESULTS_MESSAGE and cov < MIN_CITATION_COVERAGE:
                logger.warning("Low citation coverage; forcing fallback", extra={"coverage": cov})
                answer_clean = DEFAULT_NO_RESULTS_MESSAGE

        t_gen = time.perf_counter() - t0
        logger.info("Answer generated", extra={"answer_length": len(answer_clean), "t_gen": round(t_gen, 3)})

        conf_score, conf_label, conf_reason = _heuristic_confidence(answer_clean, sources)
        highlighted_url = _try_make_highlighted_pdf_for_top_source(sources)
        total_duration = time.perf_counter() - start_total

        result.update(
            {
                "answer": answer_clean,
                "confidence_score": conf_score,
                "confidence_label": conf_label,
                "confidence_reason": conf_reason,
                "sources": sources,
                "highlighted_pdf_url": highlighted_url,
                "metadata": {
                    "status": "success",
                    "retrieved": len(candidates),
                    "reranked": len(top_chunks),
                    "cited": len(sources),
                    "context_chars": len(context),
                    "citation_coverage": round(cov, 3),
                    "duration_seconds": round(total_duration, 3),
                    "stage_times": {
                        "retrieve": round(t_retrieve, 3),
                        "rerank": round(t_rerank, 3),
                        "metadata": round(t_meta, 3),
                        "llm": round(t_gen, 3),
                    },
                    "provenance": {"minio_only": True, "bucket": MINIO_BUCKET},
                },
            }
        )
        return result

    except Exception:
        logger.exception("RAG pipeline failed")
        result["answer"] = "An error occurred."
        result["confidence_score"] = 0.0
        result["confidence_label"] = "LOW"
        result["confidence_reason"] = "Error."
        result["metadata"]["status"] = "error"
        result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
        return result
