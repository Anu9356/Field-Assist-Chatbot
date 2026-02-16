# rag/rag_chain.py

import time
from typing import Dict, Any, List

from api.logger import get_logger

# LLM (your grok client)
from llm.grok_client import ask_grok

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
from rag.citation_formatter import format_citations_frontend

logger = get_logger("rag.chain")


def _llm(prompt: str, temperature: float = 0.2, max_tokens: int = 512) -> str:
    """
    Small wrapper so rag_chain uses your existing Grok client consistently.
    """
    return ask_grok(prompt=prompt, temperature=temperature, max_tokens=max_tokens)


def rag_answer(query: str, top_k: int = 6, debug: bool = False) -> Dict[str, Any]:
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

    out: Dict[str, Any] = {
        "answer": (answer_text or "").strip(),
        "citations": citations,
        "sources": citations,  # kept for backward compatibility
        "confidence_score": 0.75,          # placeholder (keep your confidence module later if needed)
        "confidence_label": "MEDIUM",
        "confidence_reason": "Based on retrieved context and reranked evidence.",
        "timing": {
            "total_s": round(time.perf_counter() - start_total, 3),
            "stages": {"retrieval_s": t_retrieval, "answer_s": t_answer},
        },
        "metadata": {
            "intent": {"intent": intent, "reason": intent_result.reason},
        },
    }

    if debug:
        out["context"] = context
        out["chunk_details"] = top_chunks
        out["debug"] = {
            "intent": {"intent": intent, "reason": intent_result.reason},
            "retrieved_count": len(candidates or []),
            "returned_count": len(top_chunks or []),
        }

    return out


def _strict_answer(query: str, context: str) -> str:
    prompt = f"""
You are answering strictly from the provided document context.

Rules:
- Use ONLY the given context.
- Do NOT guess or infer beyond the context.
- If the answer is not explicitly stated, reply exactly:
  "Insufficient information in the available documents."
- If useful, reference context ids like [1], [2].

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
