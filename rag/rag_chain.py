# rag/rag_chain.py

import time
from typing import Dict, Any, List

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
from rag.citation_formatter import format_citations_frontend

logger = get_logger("rag.chain")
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
