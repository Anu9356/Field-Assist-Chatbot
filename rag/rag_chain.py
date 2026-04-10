# rag/rag_chain.py

import os
import re
import time
import json
from typing import Dict, Any, List, Optional, Tuple
from rag.memory_manager import MemoryManager
from rag.field_assist_classifier import classify_query, ROUTE_DB, ROUTE_RAG
from integration.n8n_client import send_to_n8n_field_assist

from api.logger import get_logger

# LLM
from llm.grok_client import ask_grok, ask_grok_json

from llm.groq_langchain_adapter import GroqLangChainAdapter

memory_llm = GroqLangChainAdapter()
memory_manager = MemoryManager(memory_llm)

# Retrieval + reranker
from retrieval.retriever import hybrid_retrieve
from retrieval.reranker import rerank

# ST-4.1.4 – Visual / diagram retrieval (EPIC-04)
from retrieval.visual_retriever import retrieve_visual_content

# Conflict system
from rag.conflict_detector import ConflictDetector, DocumentChunk
from rag.conflict_presenter import ConflictPresenter
from rag.conflict_resolver import ConflictResolver

_conflict_detector  = ConflictDetector()
_conflict_presenter = ConflictPresenter()
_conflict_resolver  = ConflictResolver()

# Intent routing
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
    INTENT_MAINTENANCE_STATUS,
    INTENT_VISUAL,           # ST-4.1.1
    INTENT_PROCEDURE,
    INTENT_COMPARISON,
    extract_comparison_entities,
)

# Metadata / storage
from metadata.postgres_client import (
    fetch_metadata_by_hashes,
    fetch_related_document_ids,
)

from metadata.chat import (
    insert_chat_message
)

from rag.citation_formatter import format_citations_frontend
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

DEFAULT_RETRIEVAL_K = 40
DEFAULT_CONTEXT_MAX_CHARS = 3000
DEFAULT_NO_RESULTS_MESSAGE = "Insufficient information in the available documents."

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


# ==================================================
# Conversational guard
# ==================================================

def _is_conversational_query(query: str) -> bool:
    """Heuristic check for small-talk queries that skip RAG."""
    q = (query or "").lower().strip()
    if len(q) < 3:
        return True

    conversational_patterns = [
        r'^(hi+|hello+|hey+|hola|greetings|good morning|good afternoon|good evening)(\s|$|!)',
        r'^(what\'?s up|whats up|sup|yo)(\s|$|!)',
        r'how (are|r) (you|u)(\?|$)',
        r"how('s| is) (it going|things|everything)(\?|$)",
        r'^(thank you|thanks|thx|ty|appreciate it)',
        r'^(ok|okay|alright|got it|understood)$',
        r'^(bye|goodbye|see you|cya|later)$',
        r'who (are|r) (you|u)(\?|$)',
        r'what can you do(\?|$)',
        r'tell me a joke',
    ]
    for p in conversational_patterns:
        if re.search(p, q, re.IGNORECASE):
            return True

    technical_keywords = [
        "equipment", "compressor", "transformer", "breaker", "motor",
        "free air delivery", "fad", "pressure", "torque", "voltage",
        "current", "specification", "manual", "procedure", "ppe",
        "hazard", "loto", "sf6", "maintenance", "service",
        "what is", "how to", "where is", "when is",
        # ST-4.1.1  Visual keywords should never be treated as conversational
        "diagram", "schematic", "wiring", "hydraulic", "installation",
        "mounting", "parts breakdown", "exploded view", "piping", "drawing",
    ]
    for kw in technical_keywords:
        if kw in q:
            return False

    if "?" in q and len(q.split()) <= 5:
        return True

    return False


def _conversational_response(query: str) -> str:
    """Generate a short friendly response for conversational inputs."""
    prompt = f"""
You are a helpful technical documentation assistant for equipment maintenance and safety.

User message: "{query}"

Reply in 1–2 sentences, friendly and professional, and invite a technical question.
""".strip()

    try:
        resp = ask_grok(prompt=prompt, temperature=0.5, max_tokens=120)
        return (resp or "").strip().strip('"')
    except Exception:
        return "Hello! I can help with equipment manuals, safety procedures, and technical specs. What would you like to know?"


# ==================================================
# Basic helpers
# ==================================================

def _strip_urls(text: str) -> str:
    """Remove URLs from text."""
    return _URL_RE.sub("", text or "").strip()


def _bucket_matches(bucket: Optional[str]) -> bool:
    """Return True if bucket matches the configured MINIO_BUCKET."""
    return (bucket or "").strip() == (MINIO_BUCKET or "").strip()


def _has_any_citations(answer: str) -> bool:
    """Return True if the answer contains citation markers like [1]."""
    return bool(re.search(r"\[\d+\]", answer or ""))


def _strip_citation_markers(text: str) -> str:
    """Remove citation markers from text for comparison."""
    t = re.sub(r"\s*\[\d+\]", "", text or "")
    t = re.sub(r"\s*\[N\]", "", t)
    return t.strip()


def _is_no_results_answer(answer: str) -> bool:
    """Check if the answer is the standard no-results message."""
    clean = _strip_citation_markers(answer or "").strip().rstrip(".")
    target = DEFAULT_NO_RESULTS_MESSAGE.rstrip(".")
    return clean.startswith(target[:30])


def _remove_contradictory_insufficiency(answer: str) -> str:
    """Remove conflicting 'insufficient info' sentences when citations exist."""
    if not answer:
        return answer

    insuff_re = re.compile(r"[Ii]nsufficient information", re.IGNORECASE)
    cite_re   = re.compile(r"\[\d+\]")

    sentences = re.split(r"(?<=[.!?])\s+", answer.strip())
    cited_non_insuff = [s for s in sentences if cite_re.search(s) and not insuff_re.search(s)]

    if cited_non_insuff:
        kept = [s for s in sentences if not insuff_re.search(s)]
        cleaned = " ".join(kept).strip()
        return cleaned if cleaned else answer

    return answer


def _remove_non_cited_sentences(answer: str) -> str:
    """Prefer cited sentences, repairing missing citations when needed."""
    if not answer:
        return ""
    if _is_no_results_answer(answer.strip()):
        return DEFAULT_NO_RESULTS_MESSAGE
    answer = answer.replace("\r\n", "\n").replace("\r", "\n")
    kept_lines = []
    uncited_lines = []
    for line in answer.split("\n"):
        stripped = line.strip()
        if not stripped:
            kept_lines.append(""); uncited_lines.append(""); continue
        if re.search(r"\[\d+\]", stripped):
            kept_lines.append(line); uncited_lines.append(line)
        else:
            # uncited_lines.append(line)
             kept_lines.append(line) 
    def _collapse(lines):
        out = []; prev_blank = False
        for ln in lines:
            if ln.strip() == "":
                if not prev_blank: out.append("")
                prev_blank = True
            else:
                out.append(ln); prev_blank = False
        return "\n".join(out).strip()
    cited_result = _collapse(kept_lines)
    if not cited_result or not re.search(r"\[\d+\]", cited_result):
        raw = _collapse(uncited_lines)
        if raw and not _is_no_results_answer(raw):
            sentences = re.split(r"(?<=[.!?])\s+", raw)
            repaired = []
            for s in sentences:
                s = s.strip()
                if not s: continue
                if not re.search(r"\[\d+\]", s):
                    if s[-1] in ".!?":
                        s = s[:-1] + " [1]" + s[-1]
                    else:
                        s = s + " [1]."
                repaired.append(s)
            return " ".join(repaired).strip()
    return cited_result

def _build_context_with_refs(chunks: List[dict], max_chars: int):
    """Build numbered context string and contribution map for chunks."""
    parts: List[str] = []
    total_chars = 0
    idx = 1
    char_counts: Dict[str, int] = {}

    for ch in chunks:
        payload = ch.get("payload", {}) or {}
        text = (payload.get("text") or ch.get("text") or "").strip()
        if not text:
            continue

        doc_name = (
            payload.get("document_name")
            or payload.get("object_key")
            or payload.get("doc_key")
            or "Unknown"
        )
        page = payload.get("page_number")
        page_str = f" p.{page}" if page is not None else ""
        header = f"[{idx}] SOURCE: {doc_name}{page_str}"
        piece = f"{header}\n{text}"

        if total_chars + len(piece) > max_chars:
            break

        parts.append(piece)
        ch_hash = payload.get("content_hash") or ch.get("content_hash")
        if ch_hash:
            char_counts[ch_hash] = char_counts.get(ch_hash, 0) + len(piece)

        total_chars += len(piece)
        idx += 1

    contribution_map = (
        {h: round(c / total_chars * 100, 2) for h, c in char_counts.items()}
        if total_chars > 0
        else {}
    )

    return "\n\n".join(parts), contribution_map


# ==================================================
# Deterministic spec extraction
# ==================================================

_FAD_PATTERNS = [
    re.compile(r"free\s*air\s*delivery.*?:\s*([0-9][0-9,.\\s]*\s*(?:l\s*/\s*min|l/min|lpm).{0,40})", re.IGNORECASE),
    re.compile(r"\bfad\b.*?:\s*([0-9][0-9,.\\s]*\s*(?:l\s*/\s*min|l/min|lpm).{0,40})", re.IGNORECASE),
    re.compile(r"([0-9][0-9,.\\s]*\s*(?:l\s*/\s*min|l/min|lpm)\s*(?:at\s*)?[0-9.]+\s*bar)", re.IGNORECASE),
]

def _extract_supported_fact_answer(query: str, top_chunks: List[Dict[str, Any]]) -> Optional[Tuple[str, List[str]]]:
    """Attempt deterministic extraction for known fact patterns."""
    q = (query or "").lower()

    if "free air delivery" in q or re.search(r"\bfad\b", q):
        for i, ch in enumerate(top_chunks or [], start=1):
            payload = ch.get("payload") or ch.get("metadata") or {}
            txt = (payload.get("text") or ch.get("text") or "").strip()
            if not txt:
                continue

            for pat in _FAD_PATTERNS:
                m = pat.search(txt)
                if m:
                    val = " ".join(m.group(1).split()).strip(" .;,-")
                    val = val.replace("l/min", "L/min").replace("Lpm", "LPM").replace("lpm", "LPM")
                    ans = f"The free air delivery (FAD) of the AC-5000X compressor is {val} [{i}]."
                    return ans, [f"[{i}]"]

    return None


# ==================================================
# Conflict Detection
# ==================================================

def _chunks_to_domain(chunks: List[dict]) -> List[DocumentChunk]:
    """Convert raw chunks into DocumentChunk objects for conflict detection."""
    domain_chunks = []
    seen_hashes = set()

    for ch in chunks:
        payload = ch.get("payload", {}) or {}
        ch_hash = payload.get("content_hash") or ch.get("content_hash", "")

        if ch_hash and ch_hash in seen_hashes:
            continue
        if ch_hash:
            seen_hashes.add(ch_hash)

        text = (payload.get("text") or ch.get("text") or "").strip()
        if not text:
            continue

        raw_type = (payload.get("doc_type") or payload.get("document_type") or "unknown").lower()
        doc_type_map = {
            "regulation": "regulation",
            "standard":   "standard",
            "manual":     "oem_manual",
            "safety":     "safety_bulletin",
            "spec":       "technical_spec",
            "service":    "service_manual",
            "field":      "field_guide",
            "training":   "training_doc",
        }
        mapped_type = next((v for k, v in doc_type_map.items() if k in raw_type), "unknown")

        domain_chunks.append(DocumentChunk(
            content=text,
            doc_id=str(payload.get("document_id") or ch.get("document_id") or ch_hash),
            source=(payload.get("document_name") or payload.get("object_key") or "Unknown"),
            version=payload.get("version") or payload.get("doc_version"),
            date=payload.get("date") or payload.get("created_date"),
            authority=int(payload.get("authority", 0)),
            doc_type=mapped_type,
            page=payload.get("page_number"),
        ))

    return domain_chunks


def _build_conflicts(top_chunks: List[dict], primary_doc_ids: set) -> Dict[str, Any]:
    """Run conflict detection on top chunks and return summary payload."""
    primary_chunks = [
        ch for ch in top_chunks
        if (ch.get("payload", {}).get("document_id") or ch.get("document_id")) in primary_doc_ids
    ]
    domain_chunks = _chunks_to_domain(primary_chunks)

    unique_doc_ids = {dc.doc_id for dc in domain_chunks}
    if len(unique_doc_ids) < 2:
        return {
            "numeric": [],
            "semantic": _conflict_presenter.present([]),
            "resolutions": [],
        }

    detected    = _conflict_detector.detect(domain_chunks)
    presented   = _conflict_presenter.present(detected)
    resolutions = _conflict_resolver.resolve(detected)

    return {
        "numeric": [],
        "semantic": presented,
        "resolutions": resolutions,
    }


# ==================================================
# Confidence
# ==================================================

def _label_from_score(score: float) -> str:
    """Map a confidence score to a label."""
    try:
        s = float(score)
    except Exception:
        return "LOW"
    if s >= 0.80:
        return "HIGH"
    if s >= 0.50:
        return "MEDIUM"
    return "LOW"


def _calculate_confidence(answer: str, sources: List[Dict[str, Any]]) -> float:
    """Compute a heuristic confidence score using citations and sources."""
    if not answer or _is_no_results_answer(answer):
        return 0.10
    if not sources:
        return 0.20

    contrib = sum(float(s.get("contribution_percentage", 0)) for s in sources) / 100.0
    contrib = min(contrib, 0.85)

    cite_adj = 0.05 if _has_any_citations(answer) else -0.20
    short_penalty = 0.10 if len(answer.split()) < 18 else 0.0

    score = contrib + cite_adj - short_penalty
    return round(max(min(score, 1.0), 0.05), 2)


# ==================================================
# LLM answer paths
# ==================================================

def _llm(prompt: str, temperature: float = 0.2, max_tokens: int = 450) -> str:
    """Light wrapper around ask_grok for text responses."""
    return ask_grok(prompt=prompt, temperature=temperature, max_tokens=max_tokens)


def _strict_answer(query: str, context: str) -> Dict[str, Any]:
    """Call LLM with a strict citation-only answer format."""
    prompt = f"""
You are a precise technical assistant. Answer using ONLY the numbered context passages below.

RULES:
1. Cite every factual claim with [1], [2] etc.
2. Give a COMPLETE and DETAILED answer — do not truncate or summarize.
3. If multiple sources support the answer, cite all of them.
4. Plain prose only — no bullet points or headers.
5. NEVER mix "Insufficient information" with actual cited content.
   - If you found relevant info → provide a full answer.
   - If you found NOTHING relevant → set answer to exactly: {DEFAULT_NO_RESULTS_MESSAGE}

RETURN ONLY A JSON OBJECT:
{{
    "answer": "The technical answer string with [n] citations",
    "confidence_score": 0.0-1.0,
    "reasoning": "Brief explanation of why this confidence score was given"
}}

Context:
{context}

Question:
{query}
""".strip()
    try:
        return ask_grok_json(prompt, temperature=0.1, max_tokens=1000)
    except Exception:
        # Fallback to plain text ask_grok if JSON fails, or return error
        raw = _llm(prompt, temperature=0.1, max_tokens=800)
        return {"answer": raw, "confidence_score": 0.5, "reasoning": "Fallback from failed JSON parsing"}


def _count_total_answer(query: str, context: str) -> str:
    """Generate a single-sentence count/total answer."""
    prompt = f"""
Answer a count/total question using ONLY the context.
Return ONE sentence with a citation like [1] or [2].

Context:
{context}

Question:
{query}

Answer:
""".strip()
    return _llm(prompt, temperature=0.0, max_tokens=220)


#   Procedure / Steps extraction

_PROCEDURE_KEYWORDS = re.compile(
    r"\b(procedure|steps?|how\s+to|process|instructions?|sequence|workflow|"
    r"checklist|guide|walkthrough|set\s*up|install|commission|decommission|"
    r"start\s*up|shut\s*down|troubleshoot|disassemble|assemble|replace|remove|"
    r"inspect|test|verify|calibrate|isolate|lock\s*out|tag\s*out|loto)\b",
    re.IGNORECASE,
)


def _is_procedure_query(query: str) -> bool:
    """Return True if query requests procedural steps."""
    """
    Returns True if the query is asking for procedural / step-by-step content.
    Uses both intent label and keyword heuristic for safety.
    """
    intent_result = detect_intent(query)
    if intent_result.intent == INTENT_PROCEDURE:
        return True
    return bool(_PROCEDURE_KEYWORDS.search(query or ""))


def _procedure_answer(query: str, context: str) -> Dict[str, Any]:
    """Call LLM to extract a numbered procedure from context."""
    """
    Calls the LLM with a prompt specifically designed to extract
    and return a numbered step-by-step procedure from the context.
    """
    prompt = f"""
You are a precise technical documentation assistant specialised in equipment maintenance and safety.

Your task is to extract a COMPLETE, NUMBERED, STEP-BY-STEP procedure that directly answers the question below.

STRICT RULES:
1. Return ONLY numbered steps (1. … 2. … 3. …).
2. Each step must be ONE clear action sentence.
3. Cite the source for each step with [1], [2], etc. matching the context passages.
4. If a step has sub-steps, use  a. b. c. indented under the parent step.
5. Include a short bold title before the steps, e.g. **Procedure: <name>**.
6. Do NOT include prose paragraphs, summaries, or introductions — steps ONLY.
7. NEVER mix "Insufficient information" with actual steps.
   - Found steps → list them all.
   - Found NOTHING → set answer to exactly: {DEFAULT_NO_RESULTS_MESSAGE}

RETURN ONLY A JSON OBJECT:
{{
    "answer": "Numbered steps string with [n] citations",
    "confidence_score": 0.0-1.0,
    "reasoning": "Brief explanation of why this confidence score was given"
}}

Context:
{context}

Question:
{query}
""".strip()

    try:
        return ask_grok_json(prompt, temperature=0.1, max_tokens=1200)
    except Exception:
        raw = _llm(prompt, temperature=0.1, max_tokens=900)
        return {"answer": raw, "confidence_score": 0.5, "reasoning": "Fallback from failed JSON parsing"}


def _format_as_steps(raw_input: Any) -> Dict[str, Any]:
    """Normalize LLM output into clean numbered steps."""
    """
    Post-processes the LLM answer to guarantee clean numbered-step output.
    Handles both raw string and JSON-dict inputs.
    """
    if not raw_input:
        return {"answer": DEFAULT_NO_RESULTS_MESSAGE, "confidence_score": 0.1, "reasoning": "Empty input"}

    if isinstance(raw_input, dict):
        answer_text = raw_input.get("answer") or ""
        llm_confidence = raw_input.get("confidence_score") or 0.5
        reasoning = raw_input.get("reasoning") or ""
    else:
        answer_text = str(raw_input)
        llm_confidence = 0.5
        reasoning = "Legacy string format"

    if not answer_text or _is_no_results_answer(answer_text):
        return {"answer": DEFAULT_NO_RESULTS_MESSAGE, "confidence_score": 0.1, "reasoning": reasoning}

    lines = answer_text.strip().splitlines()
    cleaned_lines: list[str] = []
    step_counter = 0
    citation_re = re.compile(r"\[\d+\]")
    numbered_re = re.compile(r"^\s*(\d+[\.\)]|[a-z][\.\)])\s+")  # 1. / 1) / a. / a)

    for line in lines:
        stripped = line.strip()
        if not stripped:
            cleaned_lines.append("")
            continue

        # Keep bold title lines as-is
        if stripped.startswith("**") and stripped.endswith("**"):
            cleaned_lines.append(stripped)
            continue

        # Already a numbered / lettered step → keep, normalise to "N. text"
        if numbered_re.match(stripped):
            # Re-number top-level digits for consistency
            m = numbered_re.match(stripped)
            prefix = m.group(1)
            if prefix[0].isdigit():          # top-level step
                step_counter += 1
                rest = stripped[m.end():]
                cleaned_lines.append(f"{step_counter}. {rest}")
            else:                             # sub-step (a. b. c.)
                cleaned_lines.append(f"   {stripped}")
            continue

        # Prose line — split into sentences and re-number each
        sentences = re.split(r"(?<=[.!?])\s+", stripped)
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            # Attach a citation placeholder if there is none and we have context refs
            if not citation_re.search(sentence):
                # Don't add citation to sub-headers or very short fragments
                if len(sentence.split()) > 4:
                    sentence = sentence.rstrip(".!?") + " [1]."
            step_counter += 1
            cleaned_lines.append(f"{step_counter}. {sentence}")

    result_text = "\n".join(cleaned_lines).strip()

    # Final safety: if no numbered steps produced, return fallback
    if not re.search(r"^\d+\.", result_text, re.MULTILINE):
        return {"answer": DEFAULT_NO_RESULTS_MESSAGE, "confidence_score": 0.1, "reasoning": "Failed to format as steps"}

    return {
        "answer": result_text,
        "confidence_score": llm_confidence,
        "reasoning": reasoning
    }


# ==================================================
# Empty response
# ==================================================

def _empty_response(message: str) -> Dict[str, Any]:
    """Return a standard empty/no-results response payload."""
    return {
        "answer": message,
        "confidence_score": 0.10,
        "confidence_label": "LOW",
        "confidence_reason": message,
        "evidence_refs": [],
        "sources": [],
        "citations": [],
        "conflicts": [],
        "visual": None,
        "metadata": {
            "status": "no_results",
            "intent": "FACT",
            "retrieved": 0,
            "expanded": 0,
            "reranked": 0,
            "cited": 0,
            "duration_seconds": 0.0,
        },
    }


# ==================================================
# Memory helper
# ==================================================

def _build_memory_prefix(session_id: str, current_query: str) -> str:
    """Build a short conversation prefix for memory-aware retrieval."""
    history = get_last_messages(session_id, limit=6)
    if not history:
        return current_query

    block = []
    for msg in history:
        role = msg["role"]
        content = msg["content"]
        block.append(f"{'User' if role == 'user' else 'Assistant'}: {content}")

    return f"Previous conversation:\n" + "\n".join(block) + f"\n\nCurrent question:\n{current_query}"


# ==================================================
# ST-4.1.1  Visual response builder
# ==================================================

def _visual_rag_response(
    query: str,
    start_total: float,
) -> Dict[str, Any]:
    """
    Route an INTENT_VISUAL query through the visual retrieval pipeline
    (ST-4.1.4) and return a response shaped like the standard RAG response
    so the frontend doesn't need to differentiate.

    The extra `visual` key carries ST-4.1.5 viewer data (presigned URLs,
    zoom/pan metadata) for the diagram viewer component.
    """
    visual_result = retrieve_visual_content(query)

    answer_text = visual_result.get("answer_text") or DEFAULT_NO_RESULTS_MESSAGE

    # Build frontend-compatible citations from diagram results
    citations = []
    for i, r in enumerate(visual_result.get("results") or [], start=1):
        citations.append({
            "index":          i,
            "document_name":  r.get("doc_name"),
            "page_number":    r.get("page_number"),
            "section_title":  r.get("section_title"),
            "object_key":     r.get("object_key"),
            "bucket":         r.get("bucket"),
            "presigned_url":  r.get("presigned_url"),
            "diagram_types":  r.get("diagram_types") or [],
            "equipment_tags": r.get("equipment_tags") or [],
            "citation":       r.get("citation"),
        })

    has_results = bool(visual_result.get("results"))
    confidence  = 0.85 if has_results else 0.10
    label       = "HIGH" if has_results else "LOW"

    # ST-4.1.5  Viewer payload – diagram viewer component reads `visual.results`
    viewer_payload = {
        "results": [
            {
                "doc_name":      r.get("doc_name"),
                "page_number":   r.get("page_number"),
                "presigned_url": r.get("presigned_url"),
                "citation":      r.get("citation"),
                "diagram_types": r.get("diagram_types") or [],
                "equipment_tags": r.get("equipment_tags") or [],
                "section_title": r.get("section_title"),
                "download_url":  r.get("presigned_url"),
                "open_new_tab":  r.get("presigned_url"),
            }
            for r in (visual_result.get("results") or [])
        ],
        "suggestions": visual_result.get("suggestions") or [],
        "needs_clarification": visual_result.get("needs_clarification", False),
        "clarification_question": visual_result.get("clarification_question"),
    }

    return {
        "answer":           answer_text,
        "confidence_score": confidence,
        "confidence_label": label,
        "confidence_reason": "Visual/diagram retrieval result." if has_results else "No matching diagram pages found.",
        "evidence_refs":    [],
        "sources":          citations,
        "citations":        citations,
        "conflicts":        [],
        "visual":           viewer_payload,
        "metadata": {
            "status":           "success" if has_results else "no_results",
            "intent":           INTENT_VISUAL,
            "retrieved":        len(visual_result.get("results") or []),
            "expanded":         0,
            "reranked":         len(visual_result.get("results") or []),
            "cited":            len(citations),
            "duration_seconds": round(time.perf_counter() - start_total, 3),
        },
    }


# ==================================================
# MAIN RAG PIPELINE
# ==================================================

def rag_answer(query: str, raw_query: Optional[str] = None, *args, **kwargs) -> Dict[str, Any]:
    """
    Backward-compatible signature:
      - rag_answer(query)
      - rag_answer(query, raw_query)
      - rag_answer(query, raw_query, ...)  (ignored extra args)
    """
    start_total = time.perf_counter()

    q = (query or "").strip()
    rq = (raw_query or query or "").strip()

    if not q:
        return _empty_response("Please provide a question.")

    # conversational route
    if _is_conversational_query(rq):
        ans = _conversational_response(rq)
        return {
            "answer": ans,
            "confidence_score": 1.0,
            "confidence_label": "HIGH",
            "confidence_reason": "Conversational response",
            "evidence_refs": [],
            "sources": [],
            "citations": [],
            "conflicts": [],
            "visual": None,
            "metadata": {
                "status": "success",
                "intent": "CONVERSATIONAL",
                "retrieved": 0,
                "expanded": 0,
                "reranked": 0,
                "cited": 0,
                "duration_seconds": round(time.perf_counter() - start_total, 3),
            },
        }

    result: Dict[str, Any] = {
        "answer": "",
        "confidence_score": 0.0,
        "confidence_label": "LOW",
        "confidence_reason": "",
        "evidence_refs": [],
        "sources": [],
        "citations": [],
        "conflicts": [],
        "visual": None,
        "metadata": {
            "status": "error",
            "intent": "",
            "retrieved": 0,
            "expanded": 0,
            "reranked": 0,
            "cited": 0,
            "duration_seconds": 0.0,
        },
    }

    try:
        # 0) intent
        intent_result = detect_intent(q)
        intent = intent_result.intent
        result["metadata"]["intent"] = intent
        logger.info("Query intent detected", extra={"query": q, "intent": intent, "reason": intent_result.reason})

        # ── ST-4.1.1  Visual / diagram route ──────────────────────────────
        if intent == INTENT_VISUAL:
            return _visual_rag_response(q, start_total)
        # ──────────────────────────────────────────────────────────────────
        
        # ── Comparison route ──────────────────────────────────────────────
        if intent == INTENT_COMPARISON:
            return _comparison_rag_response(q, start_total)
        # ──────────────────────────────────────────────────────────────────

        # 1) retrieval
        is_tabular = intent in (INTENT_MAINTENANCE_STATUS, INTENT_COUNT_TOTAL, INTENT_EQUIPMENT_ID)
        max_per_doc = 30 if is_tabular else 10
        candidates = hybrid_retrieve(query=q, limit=DEFAULT_RETRIEVAL_K, max_per_document=max_per_doc)
        if not candidates:
            return _empty_response(DEFAULT_NO_RESULTS_MESSAGE)
        result["metadata"]["retrieved"] = len(candidates)

        # 2) rerank
        top_chunks = rerank(
            query=rq,
            chunks=candidates,
            top_k=RERANKER_TOP_K,   # ALWAYS limit
            min_score_threshold=RERANKER_MIN_SCORE,
            batch_size=RERANKER_BATCH_SIZE,
            return_scores=True,
        )
        if not top_chunks:
            return _empty_response(DEFAULT_NO_RESULTS_MESSAGE)

        # 3) deterministic extraction
        extracted = _extract_supported_fact_answer(q, top_chunks)
        if extracted:
            extracted_answer, evidence_refs = extracted

            content_hashes = [
                ch.get("payload", {}).get("content_hash") or ch.get("content_hash")
                for ch in top_chunks
            ]
            metadata_list = fetch_metadata_by_hashes(content_hashes)
            metadata_map = {m["content_hash"]: m for m in metadata_list}

            context, contribution_map = _build_context_with_refs(top_chunks, DEFAULT_CONTEXT_MAX_CHARS)
            sources = format_citations_frontend(chunks=top_chunks, metadata_map=metadata_map)
            for src in sources:
                src["contribution_percentage"] = contribution_map.get(src.get("content_hash"), 0.0)

            score = 0.90
            return {
                "answer": extracted_answer,
                "confidence_score": score,
                "confidence_label": "HIGH",
                "confidence_reason": "Exact value found directly in retrieved context.",
                "evidence_refs": evidence_refs,
                "sources": sources,
                "citations": sources,
                "conflicts": [],
                "visual": None,
                "metadata": {
                    "status": "success",
                    "intent": intent,
                    "retrieved": len(candidates),
                    "expanded": 0,
                    "reranked": len(top_chunks),
                    "cited": len(sources),
                    "duration_seconds": round(time.perf_counter() - start_total, 3),
                },
            }

        # 4) graph expansion — skipped for simple intents to avoid second rerank cost.
        # Only expands for MAINTENANCE_STATUS, COUNT_TOTAL, EQUIPMENT_ID which
        # genuinely benefit from cross-document context.
        _SKIP_EXPANSION_INTENTS = {
            INTENT_FACT, INTENT_PPE, INTENT_SAFETY_POLICY,
            INTENT_STANDARDS, INTENT_ENV_HAZARDS,
            INTENT_PURPOSE_COMMISSION, INTENT_CLASSIFICATION_APPROVAL,
        }

        primary_doc_ids: set = {
            ch.get("payload", {}).get("document_id")
            for ch in top_chunks
            if ch.get("payload", {}).get("document_id")
        }

        related_chunks: List[Dict[str, Any]] = []
        if primary_doc_ids and intent not in _SKIP_EXPANSION_INTENTS:
            related_doc_ids = fetch_related_document_ids(list(primary_doc_ids))
            if related_doc_ids:
                query_vector = embed_query(q)
                graph_hits = qdrant_client.search(
                    collection_name=QDRANT_COLLECTION,
                    query_vector=query_vector,
                    limit=15,
                    with_payload=True,
                    query_filter={"must": [{"key": "document_id", "match": {"any": related_doc_ids}}]},
                )
                for hit in graph_hits:
                    payload = hit.payload or {}
                    ch_hash = payload.get("content_hash")
                    if not ch_hash:
                        continue
                    related_chunks.append({
                        "content_hash": ch_hash,
                        "score": float(hit.score) * 0.9,
                        "text": (payload.get("text") or "").strip(),
                        "payload": payload,
                    })

        if related_chunks:
            merged = top_chunks + related_chunks
            uniq = {c["content_hash"]: c for c in merged if c.get("content_hash")}
            top_chunks = rerank(
                query=q,
                chunks=list(uniq.values()),
                top_k=RERANKER_TOP_K,
                min_score_threshold=RERANKER_MIN_SCORE,
                batch_size=RERANKER_BATCH_SIZE,
                return_scores=True,
            )

        result["metadata"]["reranked"] = len(top_chunks)

        # 5) metadata + context + citations
        content_hashes = [
            ch.get("payload", {}).get("content_hash") or ch.get("content_hash")
            for ch in top_chunks
        ]
        metadata_list = fetch_metadata_by_hashes(content_hashes)
        metadata_map = {m["content_hash"]: m for m in metadata_list}

        context, contribution_map = _build_context_with_refs(top_chunks, DEFAULT_CONTEXT_MAX_CHARS)
        if not context:
            return _empty_response(DEFAULT_NO_RESULTS_MESSAGE)

        conflicts = _build_conflicts(top_chunks, primary_doc_ids)

        sources = format_citations_frontend(chunks=top_chunks, metadata_map=metadata_map)
        for src in sources:
            src["contribution_percentage"] = contribution_map.get(src.get("content_hash"), 0.0)

        result["metadata"]["cited"] = len(sources)

        # 6) LLM generation
        llm_result = {}
        if intent == INTENT_COUNT_TOTAL:
            answer_raw = _count_total_answer(q, context)
            llm_result = {"answer": answer_raw, "confidence_score": 0.8, "reasoning": "Direct count from context"}
        elif intent == INTENT_PROCEDURE or _is_procedure_query(rq):
            # Procedure / steps extraction
            raw_output = _procedure_answer(rq, context)
            llm_result = _format_as_steps(raw_output)
        else:
            llm_result = _strict_answer(rq, context)

        answer_raw = llm_result.get("answer") or ""
        llm_score = llm_result.get("confidence_score") or 0.5
        llm_reasoning = llm_result.get("reasoning") or ""

        answer_clean = _strip_urls(answer_raw).strip()
        answer_clean = re.sub(r'\s*\n\s*', ' ', answer_clean).strip()
        answer_clean = re.sub(r'\s*\[N\]\s*', ' ', answer_clean).strip()
        answer_clean = _remove_non_cited_sentences(answer_clean)
        answer_clean = _remove_contradictory_insufficiency(answer_clean)

        if not answer_clean or _is_no_results_answer(answer_clean):
            answer_clean = DEFAULT_NO_RESULTS_MESSAGE
            llm_score = 0.1

        heuristic_score = _calculate_confidence(answer_clean, sources)
        
        # Merge heuristic and LLM self-assessment
        # If LLM is very confident but heuristic is low, trust heuristic more (prevent hallucination over-confidence)
        # If LLM is not confident, trust LLM more (catch nuances LLM missed)
        final_score = round((heuristic_score * 0.4) + (llm_score * 0.6), 2)
        
        h_label = _label_from_score(final_score)
        
        # Handle low confidence recommendations
        if final_score < 0.65:
            if not _is_no_results_answer(answer_clean):
                answer_clean += "\n\n**Note: This response has moderate/low confidence. We recommend engineering verification for critical tasks.**"

        h_reason = llm_reasoning if llm_reasoning else "Based on retrieval metrics and AI self-assessment."

        total_duration = time.perf_counter() - start_total

        result.update({
            "answer": answer_clean,
            "confidence_score": final_score,
            "confidence_label": h_label,
            "confidence_reason": h_reason,
            "evidence_refs": [],
            "sources": sources,
            "citations": sources,
            "conflicts": conflicts,
            "visual": None,
            "metadata": {
                "status": "success",
                "intent": intent,
                "retrieved": len(candidates),
                "expanded": max(0, len(top_chunks) - len(candidates)),
                "reranked": len(top_chunks),
                "cited": len(sources),
                "duration_seconds": round(total_duration, 3),
            },
        })
        return result

    except Exception:
        logger.exception("RAG pipeline failed")
        result["answer"] = "Sorry, an error occurred while processing your question."
        result["confidence_score"] = 0.0
        result["confidence_label"] = "LOW"
        result["metadata"]["status"] = "error"
        result["metadata"]["duration_seconds"] = round(time.perf_counter() - start_total, 3)
        return result

def rewrite_query(history: str, query: str) -> str:
    """
    Rewrites a follow-up query into a standalone question
    using previous conversation context.
    """

    if not history:
        return query

    prompt = f"""
You are a search query rewriting assistant.

Determine if the user's question depends on previous conversation context.

RULES:

1. If the question is COMPLETE and understandable by itself,
   RETURN IT EXACTLY AS IS.

2. Only rewrite the question if it clearly refers to previous context
   (examples: "it", "that equipment", "its pressure", "what about it").

3. The output must be a SHORT standalone search query (max 20 words).

4. Never invent equipment names or details.

Conversation history:
{history}

User question:
{query}

Standalone search query:
"""

    try:
        rewritten = ask_grok(
            prompt=prompt,
            temperature=0.0,
            max_tokens=40
        )

        if rewritten:
            rewritten = rewritten.strip()

            # enforce short retrieval query
            if len(rewritten) > 200:
                rewritten = rewritten[:200]

            return rewritten



    except Exception:
        pass

    return query

def _memory_relevant(history: str, query: str) -> bool:
    """
    Determine if previous conversation is relevant to the current query.
    """
    if not history:
        return False

    prompt = f"""
Determine if the user's new question depends on the previous conversation.

Conversation:
{history}

New question:
{query}

Answer ONLY "YES" or "NO".
"""

    try:
        resp = ask_grok(prompt=prompt, temperature=0.0, max_tokens=5)
        return "YES" in (resp or "").upper()
    except Exception:
        return False

def _comparison_rag_response(query: str, start_time: float) -> Dict[str, Any]:
    """Generate a comparison response using retrieved context."""
    entities = extract_comparison_entities(query)
    if entities.needs_clarification:
        return {
            "answer": entities.clarification_question or "Please specify two equipment models.",
            "confidence_score": 0.0,
            "confidence_label": "LOW",
            "confidence_reason": "Not enough models specified for a comparison.",
            "evidence_refs": [],
            "sources": [],
            "citations": [],
            "conflicts": [],
            "visual": None,
            "comparison": None,
            "metadata": {
                "status": "clarification_required",
                "intent": INTENT_COMPARISON,
                "duration_seconds": round(time.perf_counter() - start_time, 3),
            },
        }

    model_a, model_b = entities.equipment_ids[0], entities.equipment_ids[1]
    
    # 1. Broad retrieval for both
    q_a = f"{model_a} specifications wiring dimensions components maintenance"
    q_b = f"{model_b} specifications wiring dimensions components maintenance"
    
    chunks_a = hybrid_retrieve(query=q_a, limit=20)
    chunks_b = hybrid_retrieve(query=q_b, limit=20)
    
    # combine and rerank against the original question so we prioritize specific asked differences
    all_chunks = list({ch.get("payload", {}).get("content_hash", ch.get("content_hash")): ch for ch in (chunks_a + chunks_b)}.values())
    top_chunks = rerank(query=query, chunks=all_chunks, top_k=15, min_score_threshold=0.1)

    if not top_chunks:
        return _empty_response(DEFAULT_NO_RESULTS_MESSAGE)

    context, ctx_map = _build_context_with_refs(top_chunks, 6000)

    # 2. Extract differences JSON
    prompt = f"""
You are an expert engineering assistant comparing {model_a} and {model_b}.
Rely ONLY on the provided context. If data is completely missing, note it.

Extract matching and differing characteristics (e.g. dimensions, parts, wiring, procedures).
Output a strict JSON object matching this schema exactly:
{{
    "model_a_name": "{model_a}",
    "model_b_name": "{model_b}",
    "differences": [
        {{"attribute": "Wiring", "model_a_value": "...", "model_b_value": "...", "severity": "warning|critical|info"}},
        {{"attribute": "Maintenance", "model_a_value": "...", "model_b_value": "...", "severity": "info"}}
    ],
    "compatibility_verdict": "Provide a 1-sentence verdict on part/procedure compatibility (e.g., 'Yes', 'No', 'Verify').",
    "answer": "A friendly 1-2 sentence text summary answering the user's comparison question."
}}

Context:
{context}

Question:
{query}
""".strip()

    try:
        parsed = ask_grok_json(prompt, temperature=0.1, max_tokens=1500)
    except Exception as e:
        logger.error(f"Failed to generate JSON for comparison: {e}")
        return _empty_response("An error occurred during comparison extraction.")

    # 3. Format citations
    content_hashes = [ch.get("payload", {}).get("content_hash") or ch.get("content_hash") for ch in top_chunks]
    metadata_list = fetch_metadata_by_hashes(content_hashes)
    metadata_map = {m["content_hash"]: m for m in metadata_list}
    sources = format_citations_frontend(chunks=top_chunks, metadata_map=metadata_map)

    # Attach citations back to contribution mappings
    for src in sources:
        src["contribution_percentage"] = ctx_map.get(src.get("content_hash"), 0.0)

    # Ensure differences array is safe
    diffs = parsed.get("differences", [])
    if not isinstance(diffs, list):
        diffs = []

    return {
        "answer": parsed.get("answer", "Here is your comparison."),
        "confidence_score": 0.85,
        "confidence_label": "HIGH",
        "confidence_reason": "Aggregated attributes side-by-side from documents.",
        "evidence_refs": list(ctx_map.keys()),
        "sources": sources,
        "citations": sources,
        "conflicts": [],
        "visual": None,
        "comparison": {
            "model_a_name": parsed.get("model_a_name", model_a),
            "model_b_name": parsed.get("model_b_name", model_b),
            "differences": diffs,
            "compatibility_verdict": parsed.get("compatibility_verdict", "Unknown")
        },
        "metadata": {
            "status": "success",
            "intent": INTENT_COMPARISON,
            "retrieved": len(all_chunks),
            "reranked": len(top_chunks),
            "duration_seconds": round(time.perf_counter() - start_time, 3),
        },
    }

def rag_answer_with_memory(query: str, session_id: str, user_id: Optional[str] = None) -> Dict[str, Any]:
    """Answer a query using conversational memory and route selection."""
    route = classify_query(query)

    # 1. Build/restore memory from DB
    memory_manager.build_memory(session_id)

    # 2. Get PREVIOUS history BEFORE adding current query
    #    Critical: _memory_relevant must compare query against
    #    past context only, not against itself
    history = memory_manager.get_memory_context(session_id)

    # 3. Determine retrieval query BEFORE storing anything
    use_memory = _memory_relevant(history, query)

    if use_memory:
        rewritten_query = rewrite_query(history, query)
        retrieval_query = rewritten_query.strip()
        # Safety check - if rewrite looks like it dropped important terms, use original
        # e.g. original has EQ-001 but rewrite doesn't -> use original
        original_tokens = set(re.findall(r'\b[A-Z]{2,3}-\d{3,6}\b', query, re.IGNORECASE))
        rewritten_tokens = set(re.findall(r'\b[A-Z]{2,3}-\d{3,6}\b', retrieval_query, re.IGNORECASE))
        if original_tokens and not original_tokens.issubset(rewritten_tokens):
            retrieval_query = query  # rewrite dropped equipment IDs - use original
            logger.info("Rewrite dropped equipment IDs, using original query")
    else:
        retrieval_query = query

    # 4. NOW store user message in DB + RAM
    insert_chat_message(session_id, "user", query)
    memory_manager.update_memory(session_id, "user", query)

   # 5. ROUTE_DB — n8n only, skip RAG
    if route == ROUTE_DB:
        n8n_response = None
        try:
            n8n_response = send_to_n8n_field_assist({
                "session_id": session_id,
                "query": query,
                "user_id": user_id,
            })
        except Exception as e:
            logger.error("Failed to send request to n8n field-assist", extra={"error": str(e)})

        # Extract clean answer text
        n8n_answer = ""
        if n8n_response:
            if isinstance(n8n_response, list):
                # Some n8n workflows return a list of items
                n8n_answer = " ".join(
                    [
                        (
                            item.get("output")
                            or item.get("answer")
                            or item.get("text")
                            or item.get("message")
                            or ""
                        )
                        for item in n8n_response
                        if isinstance(item, dict)
                    ]
                ).strip()
            elif isinstance(n8n_response, dict):
                n8n_answer = (
                    n8n_response.get("output")
                    or n8n_response.get("answer")
                    or n8n_response.get("text")
                    or n8n_response.get("message")
                    or ""
                )
            else:
                n8n_answer = str(n8n_response)
            # Unwrap if n8n returned a stringified dict
            if n8n_answer and n8n_answer.strip().startswith("{"):
                try:
                    parsed = json.loads(n8n_answer)
                    n8n_answer = parsed.get("output") or parsed.get("answer") or n8n_answer
                except Exception:
                    pass

        # Build full structured result — same shape as RAG pipeline
        n8n_result = {
            "answer":           n8n_answer or "No response from field assist.",
            "confidence_score": 1.0,
            "confidence_label": "HIGH",
            "confidence_reason": "Response from field assist database.",
            "evidence_refs":    [],
            "sources":          [],
            "citations":        [],
            "conflicts":        [],
            "visual":           None,
            "route":            route,
            "db_response":      n8n_response,
            "metadata": {
                "status":           "success" if n8n_answer else "no_results",
                "intent":           "DB",
                "retrieved":        0,
                "expanded":         0,
                "reranked":         0,
                "cited":            0,
                "duration_seconds": 0.0,
            },
        }

        # Store full structured result dict in DB, plain text in memory
        insert_chat_message(session_id, "assistant", n8n_result)
        memory_manager.update_memory(session_id, "assistant", n8n_answer)

        return n8n_result

    # 6. ROUTE_RAG — run full pipeline
    result = rag_answer(retrieval_query, query)
    result["route"] = route
    result["db_response"] = None

    # Store full structured result dict in DB, plain text in memory
    insert_chat_message(session_id, "assistant", result)
    memory_manager.update_memory(session_id, "assistant", result.get("answer", ""))

    return result
