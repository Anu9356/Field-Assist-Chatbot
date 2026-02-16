# rag/rag_chain.py

import os
import re
import time

from typing import List, Dict
# from transformers import pipeline
from typing import Dict, Any, List, Optional

from api.logger import get_logger

# LLM (your grok client)
from llm.grok_client import ask_grok, ask_grok_json


# Retrieval + reranker (your files)
from retrieval.retriever import hybrid_retrieve
from retrieval.reranker import rerank

# Intent
from rag.query_intent import (
    detect_intent,
    INTENT_FACT,
    INTENT_COUNT_TOTAL,
    INTENT_EQUIPMENT_ID,
    INTENT_PPE,
    INTENT_SAFETY_POLICY,
    INTENT_STANDARDS,
    INTENT_ENV_HAZARDS,
    INTENT_PURPOSE_COMMISSION,
    INTENT_CLASSIFICATION_APPROVAL,
)

# Citations formatter (your file)
from llm.grok_client import ask_grok

from metadata.postgres_client import (
    fetch_metadata_by_hashes,
    fetch_related_document_ids,
)

from rag.citation_formatter import format_citations_frontend
from ingestion.minio_client import download_object, upload_file, presigned_get_url
from rag.pdf_highlighter import highlight_pdf_page

from embeddings.hf_embeddings import embed_query
from vectorstore.qdrant_client import client as qdrant_client
from config import (
    MINIO_BUCKET,
    RERANKER_TOP_K,
    RERANKER_MIN_SCORE,
    RERANKER_BATCH_SIZE,
    QDRANT_COLLECTION,
)

logger = get_logger("rag.chain")

DEFAULT_RETRIEVAL_K = 20
DEFAULT_CONTEXT_MAX_CHARS = 12000
DEFAULT_NO_RESULTS_MESSAGE = "Insufficient information in the available documents."

HIGHLIGHT_PREFIX = os.getenv("HIGHLIGHT_PREFIX", "highlights/")
HIGHLIGHT_URL_EXPIRY = int(os.getenv("HIGHLIGHT_URL_EXPIRY_SECONDS", "3600"))

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)




# --------------------------------------------------
# Helpers
# --------------------------------------------------

def _strip_urls(text: str) -> str:
    return _URL_RE.sub("", text or "").strip()


def _bucket_matches(bucket: Optional[str]) -> bool:
    return (bucket or "").strip() == (MINIO_BUCKET or "").strip()


def _has_any_citations(answer: str) -> bool:
    return bool(re.search(r"\[\d+\]", answer or ""))


# rag/rag_chain.py




# --------------------------------------------------
# Context Builder
# --------------------------------------------------

def _build_context_with_refs(chunks: List[dict], max_chars: int):
    """
    Build context string with citations and compute contribution per chunk.
    Returns:
        context_str: str
        contribution_map: Dict[content_hash, contribution_percentage]
    """
    parts = []
    total_chars = 0
    idx = 1
    char_counts = {}

    for ch in chunks:
        text = (ch.get("payload", {}).get("text") or ch.get("text") or "").strip()
        if not text:
            continue

        piece = f"{text}\n[{idx}]"
        if total_chars + len(piece) > max_chars:
            break

        parts.append(piece)
        ch_hash = ch.get("payload", {}).get("content_hash") or ch.get("content_hash")
        char_counts[ch_hash] = char_counts.get(ch_hash, 0) + len(piece)
        total_chars += len(piece)
        idx += 1

    # Compute contribution %
    contribution_map = {h: round(c / total_chars * 100, 2) for h, c in char_counts.items()}

    return "\n\n".join(parts), contribution_map



# --------------------------------------------------
# Confidence
# --------------------------------------------------

def _heuristic_confidence(answer: str, sources: List[Dict[str, Any]]) -> float:
    ans = (answer or "").strip().lower()

    if ans.startswith("insufficient information"):
        return 0.10

    if not _has_any_citations(answer):
        return 0.20

    n = len(sources or [])
    if n <= 2:
        return 0.55
    if n <= 4:
        return 0.75
    return 0.85


# --------------------------------------------------
# Highlight PDF
# --------------------------------------------------

# def _try_make_highlighted_pdf_for_top_source(sources: List[dict]) -> Optional[str]:
#     if not sources:
#         return None

#     top = sources[0]
#     bucket = top.get("bucket")
#     object_key = top.get("object_key")
#     page_number = top.get("page_number")

#     if not bucket or not object_key or not page_number:
#         return None

#     if not _bucket_matches(bucket):
#         return None

#     try:
#         local_pdf = download_object(bucket, object_key)
#         chunk_text = top.get("preview_text") or ""
#         out_pdf, hits = highlight_pdf_page(local_pdf, int(page_number), chunk_text)

#         if hits <= 0:
#             return None

#         safe_name = os.path.basename(object_key).replace(" ", "_")
#         highlight_key = f"{HIGHLIGHT_PREFIX}{safe_name}.highlighted.p{page_number}.pdf"

#         upload_file(bucket, highlight_key, out_pdf, content_type="application/pdf")
#         return presigned_get_url(bucket, highlight_key, expiry_seconds=HIGHLIGHT_URL_EXPIRY)

def _label_from_score(score: float) -> str:
    try:
        s = float(score)
    except Exception:
        return "LOW"
    if s >= 0.80:
        return "HIGH"
    if s >= 0.50:
        return "MEDIUM"
    return "LOW"


def _chunk_meta_brief(c: Dict[str, Any]) -> Dict[str, Any]:
    payload = c.get("payload") or c.get("metadata") or {}
    return {
        "rerank_score": c.get("rerank_score"),
        "vector_score": c.get("vector_score"),
        "doc": payload.get("object_key") or payload.get("doc_key") or payload.get("document_name"),
        "page": payload.get("page_number"),
        "section": payload.get("section_title"),
    }


def _llm_confidence_using_scores(
    query: str,
    context: str,
    answer: str,
    top_chunks: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    LLM generates confidence using:
    - evidence support from CONTEXT
    - retrieval signals (rerank_score, vector_score) as hints only
    """
    ans = (answer or "").strip()

    # Hard rule: "insufficient" must be low
    if ans == "Insufficient information in the available documents.":
        return {
            "confidence_score": 0.10,
            "confidence_label": "LOW",
            "confidence_reason": "Answer not explicitly supported by retrieved context.",
            "evidence_refs": [],
        }

    # Build a compact evidence summary from reranker/retriever signals
    briefs = []
    for i, c in enumerate(top_chunks or [], start=1):
        b = _chunk_meta_brief(c)
        briefs.append(
            {
                "ref": f"[{i}]",
                "rerank_score": b["rerank_score"],
                "vector_score": b["vector_score"],
                "doc": b["doc"],
                "page": b["page"],
                "section": b["section"],
            }
        )

    prompt = f"""
Return ONLY a valid JSON object.

You are evaluating confidence that ANSWER is supported by CONTEXT.
Use ONLY CONTEXT to judge factual support.
You may use retrieval scores ONLY as weak hints (they never override missing evidence).

Rules:
- If ANSWER contains anything not clearly supported by CONTEXT -> reduce confidence.
- HIGH only if answer is directly and unambiguously supported.
- MEDIUM if partially supported or some ambiguity.
- LOW if weak/no support.
- confidence_score must be in [0.0, 1.0]
- confidence_label must be one of: LOW, MEDIUM, HIGH
- evidence_refs must be a list of context refs that support the answer, e.g. ["[1]", "[3]"]
- confidence_reason: one short sentence (<= 20 words)

QUESTION:
{query}

ANSWER:
{ans}

CONTEXT:
{context}

RETRIEVAL_HINTS (do not treat as evidence):
{briefs}

Return JSON with keys:
confidence_score, confidence_label, confidence_reason, evidence_refs
""".strip()

    try:
        obj = ask_grok_json(prompt=prompt, temperature=0.0, max_tokens=220)

        score = float(obj.get("confidence_score", 0.0))
        score = max(0.0, min(1.0, score))

        label = (obj.get("confidence_label") or _label_from_score(score)).strip().upper()
        if label not in ("LOW", "MEDIUM", "HIGH"):
            label = _label_from_score(score)

        reason = (obj.get("confidence_reason") or "").strip()[:240]
        refs = obj.get("evidence_refs") or []
        if not isinstance(refs, list):
            refs = []

        return {
            "confidence_score": round(score, 2),
            "confidence_label": label,
            "confidence_reason": reason or "Confidence based on evidence support in retrieved context.",
            "evidence_refs": refs[:6],
        }
    except Exception:
        # If JSON mode fails, fail-safe low-medium (don’t lie)
        return {
            "confidence_score": 0.45,
            "confidence_label": "MEDIUM",
            "confidence_reason": "Confidence evaluation failed; returning conservative estimate.",
            "evidence_refs": [],
        }


def _llm(prompt: str, temperature: float = 0.2, max_tokens: int = 512) -> str:
    """
    Small wrapper so rag_chain uses your existing Grok client consistently.
    """
    return ask_grok(prompt=prompt, temperature=temperature, max_tokens=max_tokens)


def rag_answer(query: str, top_k: int = 6, debug: bool = False) -> Dict[str, Any]:
        logger.exception("Highlighting failed")
        return None


# --------------------------------------------------
# MAIN RAG PIPELINE
# --------------------------------------------------

def rag_answer(query: str) -> Dict[str, Any]:
    start_total = time.perf_counter()

    q = (query or "").strip()
    if not q:
        return _empty_response("Empty query")

    # 1) intent
    intent_result = detect_intent(q)
    intent = intent_result.intent

    logger.info(
        "Query intent detected",
        extra={"query": q, "intent": intent, "reason": intent_result.reason},
    )

    # 2) retrieve + rerank
    t0 = time.perf_counter()

    candidates = hybrid_retrieve(
        query=q,
        limit=max(40, top_k * 8),
        score_threshold=0.10,
        diversify_by_document=True,
        max_per_document=6,
    )

    # reranker expects each chunk has text in payload or text field (your retriever provides both)
    top_chunks = rerank(
        query=q,
        chunks=candidates,
        top_k=top_k,
        return_scores=True,
        show_progress_bar=False,
    )

    t_retrieval = round(time.perf_counter() - t0, 3)

    if not top_chunks:
        return _empty_response("Insufficient information in the available documents.")

    # 3) build context with stable refs [1],[2]...
    ctx_parts: List[str] = []
    for i, c in enumerate(top_chunks, start=1):
        txt = (c.get("text") or (c.get("payload") or {}).get("text") or "").strip()
        if not txt:
            continue
        ctx_parts.append(f"[{i}]\n{txt}")

    context = "\n\n".join(ctx_parts).strip()
    if not context:
        return _empty_response("Insufficient information in the available documents.")

    # 4) route
    t1 = time.perf_counter()

    if intent == INTENT_COUNT_TOTAL:
        answer_text = _count_total_answer(q, context)
    else:
        answer_text = _strict_answer(q, context)

    t_answer = round(time.perf_counter() - t1, 3)

    # 5) citations for UI (presigned URLs)
    citations = format_citations_frontend(top_chunks)

    conf = _llm_confidence_using_scores(q, context, answer_text, top_chunks)

    out: Dict[str, Any] = {
        "answer": (answer_text or "").strip(),
        "citations": citations,
        "sources": citations,  # backward compatibility
        "confidence_score": conf["confidence_score"],
        "confidence_label": conf["confidence_label"],
        "confidence_reason": conf["confidence_reason"],
        "evidence_refs": conf.get("evidence_refs", []),
        "timing": {
            "total_s": round(time.perf_counter() - start_total, 3),
            "stages": {"retrieval_s": t_retrieval, "answer_s": t_answer},
        },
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
        return result

    try:
        # --------------------------------------------
        # 1️⃣ Dense Retrieval
        # --------------------------------------------
        candidates = hybrid_retrieve(query, limit=DEFAULT_RETRIEVAL_K)

        if not candidates:
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["metadata"]["status"] = "no_results"
            return result

        # --------------------------------------------
        # 2️⃣ First Rerank
        # --------------------------------------------
        top_chunks = rerank(
            query=query,
            chunks=candidates,
            top_k=RERANKER_TOP_K,
            min_score_threshold=RERANKER_MIN_SCORE,
            batch_size=RERANKER_BATCH_SIZE,
            return_scores=True,
        )

        if not top_chunks:
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["metadata"]["status"] = "no_results_after_rerank"
            return result

        # --------------------------------------------
        # 3️⃣ Relationship Expansion (POST-RERANK)
        # --------------------------------------------
        top_doc_ids = {
            ch.get("payload", {}).get("document_id")
            for ch in top_chunks
            if ch.get("payload", {}).get("document_id")
        }

        related_chunks = []

        if top_doc_ids:
            related_doc_ids = fetch_related_document_ids(list(top_doc_ids))

            if related_doc_ids:
                query_vector = embed_query(query.strip())

                graph_hits = qdrant_client.search(
                    collection_name=QDRANT_COLLECTION,
                    query_vector=query_vector,
                    limit=15,
                    with_payload=True,
                    query_filter={
                        "must": [
                            {
                                "key": "document_id",
                                "match": {"any": related_doc_ids},
                            }
                        ]
                    },
                )

                for hit in graph_hits:
                    payload = hit.payload or {}
                    ch = payload.get("content_hash")
                    if not ch:
                        continue

                    related_chunks.append({
                        "content_hash": ch,
                        "score": float(hit.score) * 0.9,
                        "text": (payload.get("text") or "").strip(),
                        "payload": payload,
                    })

        # --------------------------------------------
        # 4️⃣ Merge + Deduplicate
        # --------------------------------------------
        if related_chunks:
            merged = top_chunks + related_chunks
            unique = {}
            for ch in merged:
                unique[ch["content_hash"]] = ch

            merged_chunks = list(unique.values())

            # --------------------------------------------
            # 🔥 SECOND RERANK
            # --------------------------------------------
            top_chunks = rerank(
                query=query,
                chunks=merged_chunks,
                top_k=RERANKER_TOP_K,
                min_score_threshold=RERANKER_MIN_SCORE,
                batch_size=RERANKER_BATCH_SIZE,
                return_scores=True,
            )

        # --------------------------------------------
        # 5️⃣ Metadata Fetch
        # --------------------------------------------
        content_hashes = [
            ch.get("payload", {}).get("content_hash") or ch.get("content_hash")
            for ch in top_chunks
        ]

        metadata_list = fetch_metadata_by_hashes(content_hashes)
        metadata_map = {m["content_hash"]: m for m in metadata_list}
        

        
        # --------------------------------------------
        # 6️⃣ Build Context
        # --------------------------------------------
        context, contribution_map = _build_context_with_refs(top_chunks, DEFAULT_CONTEXT_MAX_CHARS)


        if not context:
            result["answer"] = DEFAULT_NO_RESULTS_MESSAGE
            result["confidence_score"] = 0.10
            result["metadata"]["status"] = "empty_context"
            return result

        # --------------------------------------------
        # 7️⃣ Format Citations
        # --------------------------------------------
        sources = format_citations_frontend(
            chunks=top_chunks,
            metadata_map=metadata_map,
        )
        # Add contribution percentage to each source
        for src in sources:
            ch_hash = src.get("content_hash")
            if ch_hash in contribution_map:
                src["contribution_percentage"] = contribution_map[ch_hash]
            else:
                src["contribution_percentage"] = 0.0



        # --------------------------------------------
        # 8️⃣ LLM Generation
        # --------------------------------------------
        prompt = f"""
You are a helpful technical assistant.

STRICT RULES:
- Use ONLY the provided context.
- Every factual sentence MUST end with citations like [1] or [2].
- If not supported, reply exactly:
Insufficient information in the available documents.

Context:
{context}

Question:
{query}

Answer:
""".strip()
    return _llm(prompt, temperature=0.2, max_tokens=512)


def _count_total_answer(query: str, context: str) -> str:
    prompt = f"""
You are answering a "how many / total / count" question strictly from the provided context.

Rules:
- Count ONLY items explicitly listed in the context.
- Do NOT infer missing pages/rows.
- If ambiguous, reply exactly:
  "Insufficient information in the available documents."
- Prefer referencing context ids like [1], [2].

Context:
{context}

Question:
{query}

Answer in one sentence:
""".strip()
    return _llm(prompt, temperature=0.0, max_tokens=220)


def _empty_response(message: str) -> Dict[str, Any]:
    return {
        "answer": message,
        "confidence_score": 0.1,
        "confidence_label": "LOW",
        "confidence_reason": message,
        "sources": [],
        "citations": [],
        "timing": {"total_s": 0, "stages": {}},
    }

        answer = ask_grok(prompt=prompt, temperature=0.1)
        answer_clean = _strip_urls(answer or "").strip()

        if not _has_any_citations(answer_clean):
            answer_clean = DEFAULT_NO_RESULTS_MESSAGE

        # --------------------------------------------
        # 9️⃣ Confidence + Highlight
        # --------------------------------------------
        confidence_score = _heuristic_confidence(answer_clean, sources)
        # highlighted_url = _try_make_highlighted_pdf_for_top_source(sources)

        total_duration = time.perf_counter() - start_total

        result.update({
            "answer": answer_clean,
            "confidence_score": confidence_score,
            "sources": sources,
            # "highlighted_pdf_url": highlighted_url,
            "metadata": {
                "status": "success",
                "retrieved": len(candidates),
                "reranked": len(top_chunks),
                "cited": len(sources),
                "duration_seconds": round(total_duration, 3),
            },
        })

        return result

    except Exception:
        logger.exception("RAG pipeline failed")
        result["answer"] = "Sorry, an error occurred."
        result["confidence_score"] = 0.0
        result["metadata"]["status"] = "error"
        return result
