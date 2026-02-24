# rag/rag_chain.py

import os
import re
import time

from typing import Dict, Any, List, Optional

from api.logger import get_logger

# LLM — single import covers both plain-text and JSON modes
from llm.grok_client import ask_grok, ask_grok_json

# Retrieval + reranker
from retrieval.retriever import hybrid_retrieve
from retrieval.reranker import rerank

# for detecting conflicts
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
)

# Metadata / storage
from metadata.postgres_client import (
    fetch_metadata_by_hashes,
    fetch_related_document_ids,
    fetch_domains_by_document_ids,
    insert_chat_message,
    get_last_messages,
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


def _is_conversational_query(query: str) -> bool:
    """
    Detect if query is a greeting, small talk, or conversational message
    that doesn't require technical document retrieval.
    
    Returns True for: greetings, how are you, thanks, jokes, etc.
    Returns False for: technical questions about equipment, safety, procedures
    """
    q = query.lower().strip()
    
    # Empty or very short (likely not a real question)
    if len(q) < 3:
        return True
    
    # Greetings and small talk
    conversational_patterns = [
        # Greetings
        r'^(hi+|hello+|hey+|hola|greetings|good morning|good afternoon|good evening)(\s|$|!)',
        r'^(what\'?s up|whats up|sup|yo)(\s|$|!)',
        
        # How are you variants
        r'how (are|r) (you|u)(\?|$)',
        r"how('s| is) (it going|things|everything)(\?|$)",
        r'how do you do(\?|$)',
        
        # Thanks and acknowledgments
        r'^(thank you|thanks|thx|ty|appreciate it)',
        r'^(ok|okay|alright|got it|understood)',
        
        # Goodbyes
        r'^(bye|goodbye|see you|cya|later|catch you later)',
        
        # Questions about the assistant itself
        r'who (are|r) (you|u)(\?|$)',
        r'what (are|r) (you|u)(\?|$)',
        r'(can|do) you help(\?|$)',
        r'what can you do(\?|$)',
        
        # Random small talk
        r'^(nice|cool|awesome|great|perfect)(\s|!|$)',
        r'tell me a joke',
        r"how('s| is) (the )?weather",

        # Personal information / off-topic
        r"(my name is|i am|i'm|call me)",
        r'(who am i|do you (know|remember) me)',
        r'(where (am i|do i live))',
        r"(what('s| is) my (name|age|job|email))",
        r'(tell me about (me|myself))',
    ]
    
    for pattern in conversational_patterns:
        if re.search(pattern, q, re.IGNORECASE):
            return True
    
    # Technical keywords that indicate NOT conversational
    technical_keywords = [
        'equipment', 'voltage', 'current', 'pressure', 'torque',
        'safety', 'procedure', 'manual', 'specification', 'standard',
        'maintenance', 'repair', 'install', 'operate', 'circuit',
        'breaker', 'transformer', 'motor', 'pump', 'valve',
        'ppe', 'hazard', 'warning', 'caution', 'lockout',
        'sf6', 'oil', 'gas', 'electrical', 'mechanical',
        'what is', 'how to', 'when to', 'where is', 'why does',
        'list', 'describe', 'explain', 'compare', 'calculate',
    ]
    
    # If query contains technical keywords, it's NOT conversational
    for keyword in technical_keywords:
        if keyword in q:
            return False
    
    # If it's a question (contains ?) but no technical keywords, 
    # still treat as conversational if very short
    if '?' in q and len(q.split()) <= 5:
        # Short questions without technical terms are likely conversational
        # e.g. "What's up?", "You good?", "All set?"
        return True
    
    return False


def _conversational_response(query: str) -> str:
    """
    Generate a friendly conversational response for greetings and small talk.
    Uses LLM to be natural and helpful while redirecting to technical queries.
    """
    prompt = f"""
You are a helpful technical documentation assistant for equipment maintenance and safety.

The user sent a conversational message: "{query}"

Respond in a friendly, professional way. Keep it brief (1-2 sentences).
Then gently mention you're here to help with technical questions about equipment, 
safety procedures, maintenance manuals, or specifications.

Examples:
User: "Hi"
You: "Hello! I'm here to help you with equipment manuals, safety procedures, and technical specifications. What would you like to know?"

User: "How are you?"
You: "I'm doing great, thanks for asking! I'm ready to help you find information about equipment maintenance, safety procedures, or technical specifications. What can I assist you with?"

User: "Thanks"
You: "You're welcome! Let me know if you need help with any equipment documentation or safety procedures."

Now respond to: "{query}"
""".strip()
    
    try:
        response = ask_grok(prompt=prompt, temperature=0.7, max_tokens=150)
        # Strip the response and remove any surrounding quotes the LLM might add
        cleaned = response.strip()
        if cleaned.startswith('"') and cleaned.endswith('"'):
            cleaned = cleaned[1:-1]
        return cleaned
    except Exception:
        # Fallback if LLM fails
        return (
            "Hello! I'm here to help you with equipment manuals, safety procedures, "
            "and technical specifications. What would you like to know?"
        )




# --------------------------------------------------
# Basic helpers
# --------------------------------------------------

def _strip_urls(text: str) -> str:
    return _URL_RE.sub("", text or "").strip()


def _bucket_matches(bucket: Optional[str]) -> bool:
    return (bucket or "").strip() == (MINIO_BUCKET or "").strip()


def _has_any_citations(answer: str) -> bool:
    """Check if answer has valid numeric citations like [1], [2], [1][3].
    Does NOT match literal [N] which the LLM sometimes writes incorrectly."""
    return bool(re.search(r"\[\d+\]", answer or ""))


def _remove_contradictory_insufficiency(answer: str) -> str:
    """
    Remove the 'Insufficient information...' sentence when the answer already
    contains other cited sentences. The LLM sometimes appends it as a hedge
    even after providing a valid cited answer.

    Works on single-line prose (typical LLM output) and multi-line answers.
    If the insufficiency message is the ONLY content, it is preserved.
    """
    if not answer:
        return answer

    INSUFF_RE = re.compile(r"[Ii]nsufficient information", re.IGNORECASE)
    # Match valid numeric citations [1], [2], [1][3] — NOT literal [N]
    CITE_RE   = re.compile(r"\[\d+\]")

    # Split into individual sentences on sentence-ending punctuation
    sentences = re.split(r"(?<=[.!?])\s+", answer.strip())

    # Find cited sentences that are NOT the insufficiency sentence
    cited_non_insuff = [
        s for s in sentences
        if CITE_RE.search(s) and not INSUFF_RE.search(s)
    ]

    # Only strip when real cited content exists — otherwise keep the message
    if cited_non_insuff:
        kept = [s for s in sentences if not INSUFF_RE.search(s)]
        cleaned = " ".join(kept).strip()
        return cleaned if cleaned else answer

    return answer

def _remove_non_cited_sentences(answer: str) -> str:
    """
    Remove lines/sentences that contain no citation marker [N].
    Preserves blank lines that separate paragraphs.
    """
    if not answer:
        return ""

    answer = answer.replace("\r\n", "\n").replace("\r", "\n")

    kept_lines = []
    for line in answer.split("\n"):
        stripped = line.strip()
        if not stripped:
            kept_lines.append("")
            continue
        if re.search(r"\[\d+\]", stripped):
            kept_lines.append(line)
        # lines with no citation are silently dropped

    # Collapse consecutive blank lines
    result_lines: List[str] = []
    prev_blank = False
    for ln in kept_lines:
        if ln.strip() == "":
            if not prev_blank:
                result_lines.append("")
            prev_blank = True
        else:
            result_lines.append(ln)
            prev_blank = False

    return "\n".join(result_lines).strip()


# --------------------------------------------------
# Context Builder
# --------------------------------------------------

def _build_context_with_refs(chunks: List[dict], max_chars: int):
    """
    Build numbered context string and compute per-chunk contribution %.
    Each chunk is labelled with [N] and its source document name so the
    LLM can produce accurate per-source citations.
    Returns (context_str, contribution_map).
    """
    parts: List[str] = []
    total_chars = 0
    idx = 1
    char_counts: Dict[str, int] = {}

    for ch in chunks:
        payload = ch.get("payload", {})
        text = (payload.get("text") or ch.get("text") or "").strip()
        if not text:
            continue

        # Include doc name + page in the chunk header so the LLM knows
        # exactly which source each [N] reference belongs to.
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
        char_counts[ch_hash] = char_counts.get(ch_hash, 0) + len(piece)
        total_chars += len(piece)
        idx += 1

    contribution_map = (
        {h: round(c / total_chars * 100, 2) for h, c in char_counts.items()}
        if total_chars > 0
        else {}
    )

    return "\n\n".join(parts), contribution_map


# --------------------------------------------------
# Conflict Detection
# --------------------------------------------------

def _detect_numeric_conflicts(chunks: List[dict], top_doc_ids: Optional[set] = None):
    """
    Detect engineering-value conflicts across primary documents only.

    Guards:
    1. Only chunks whose document_id is in top_doc_ids (pre-expansion primary set).
    2. A conflict requires >=2 distinct document_ids — same doc on multiple pages is NOT a conflict.
    3. Numeric range filters block malformed captures (e.g. "000 v" from "500,000 V").
    """
    FIELD_PATTERNS = {
        "torque":      (r"(\d+(?:\.\d+)?)\s*(Nm|N\u00b7m)",    0.1,   5000),
        "voltage":     (r"(\d+(?:[.,]\d+)?)\s*(V)\b",           1,     1000),
        "voltage_kv":  (r"(\d+(?:[.,]\d+)?)\s*(kV)\b",          0.1,   500),
        "current":     (r"(\d+(?:\.\d+)?)\s*(A|Amp|Amps)\b",    0.1,   10000),
        "pressure":    (r"(\d+(?:\.\d+)?)\s*(bar|psi)\b",       0.01,  5000),
    }

    field_value_docs: Dict[str, Dict[str, set]] = {}

    for ch in chunks:
        payload = ch.get("payload", {})
        doc_id = payload.get("document_id") or ch.get("document_id")

        if top_doc_ids and doc_id not in top_doc_ids:
            continue

        text = (payload.get("text") or ch.get("text") or "").strip()
        if not text:
            continue

        for field, (pattern, min_val, max_val) in FIELD_PATTERNS.items():
            for match in re.findall(pattern, text, re.IGNORECASE):
                raw_num = match[0].replace(",", "")
                raw_unit = match[1]
                try:
                    num = float(raw_num)
                except ValueError:
                    continue
                if not (min_val <= num <= max_val):
                    continue

                normalised = f"{raw_num} {raw_unit}"
                field_value_docs.setdefault(field, {})
                field_value_docs[field].setdefault(normalised, set())
                if doc_id:
                    field_value_docs[field][normalised].add(doc_id)

    conflicts = []
    for field, values_dict in field_value_docs.items():
        if len(values_dict) <= 1:
            continue

        all_doc_ids: set = set()
        for doc_set in values_dict.values():
            all_doc_ids |= doc_set

        if len(all_doc_ids) < 2:
            continue

        # Guard: skip if the conflicting values come from documents that are
        # clearly about different equipment families.
        # We detect this by checking if the document names share no common
        # meaningful token (e.g. "Substation" vs "HVAC" → different families).
        # Collect doc names for each value.
        value_doc_names: Dict[str, set] = {}
        for ch in chunks:
            payload = ch.get("payload", {})
            doc_id = payload.get("document_id") or ch.get("document_id")
            doc_name = (
                payload.get("document_name")
                or payload.get("object_key")
                or ""
            ).lower()
            text = (payload.get("text") or ch.get("text") or "").strip()
            for val in values_dict:
                num_part = val.split()[0]
                unit_part = val.split()[1] if len(val.split()) > 1 else ""
                pattern = re.compile(
                    r"\b" + re.escape(num_part) + r"\s*" + re.escape(unit_part) + r"\b",
                    re.IGNORECASE
                )
                if pattern.search(text) and doc_id:
                    value_doc_names.setdefault(val, set())
                    value_doc_names[val].add(doc_name)

        # Extract equipment-family tokens from doc names (words > 3 chars,
        # excluding generic words like "manual", "equipment", "procedures")
        GENERIC = {"manual", "equipment", "procedures", "documents", "work",
                   "orders", "safety", "procedure", "version", "pages"}

        def _family_tokens(names: set) -> set:
            tokens = set()
            for n in names:
                for w in re.split(r"[\W_]+", n):
                    w = w.lower().strip()
                    if len(w) > 3 and w not in GENERIC and not w.isdigit():
                        tokens.add(w)
            return tokens

        # If every pair of values has ZERO shared family tokens → different
        # equipment families → not a real conflict, skip it.
        value_list = list(value_doc_names.keys())
        cross_family = False
        for i in range(len(value_list)):
            for j in range(i + 1, len(value_list)):
                tokens_i = _family_tokens(value_doc_names.get(value_list[i], set()))
                tokens_j = _family_tokens(value_doc_names.get(value_list[j], set()))
                if tokens_i and tokens_j and tokens_i.isdisjoint(tokens_j):
                    cross_family = True
                    break
            if cross_family:
                break

        if cross_family:
            logger.debug(
                "Skipping cross-family conflict",
                extra={"field": field, "values": list(values_dict.keys())},
            )
            continue

        recommended = max(values_dict.items(), key=lambda x: len(x[1]))[0]
        conflicts.append({
            "field": field,
            "conflicting_values": list(values_dict.keys()),
            "recommended_value": recommended,
        })

    return conflicts

def _chunks_to_domain(chunks: List[dict]) -> List[DocumentChunk]:
    """
    Convert RAG pipeline dicts into DocumentChunk objects
    for semantic / safety / procedural conflict detection.
    """
    domain_chunks = []
    seen_hashes = set()

    for ch in chunks:
        payload = ch.get("payload", {})
        ch_hash = payload.get("content_hash") or ch.get("content_hash", "")

        if ch_hash in seen_hashes:
            continue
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
        mapped_type = next(
            (v for k, v in doc_type_map.items() if k in raw_type),
            "unknown"
        )

        domain_chunks.append(DocumentChunk(
            content   = text,
            doc_id    = str(payload.get("document_id") or ch.get("document_id") or ch_hash),
            source    = (
                payload.get("document_name")
                or payload.get("object_key")
                or payload.get("doc_key")
                or "Unknown"
            ),
            version   = payload.get("version") or payload.get("doc_version"),
            date      = payload.get("date") or payload.get("created_date"),
            authority = int(payload.get("authority", 0)),
            doc_type  = mapped_type,
            page      = payload.get("page_number"),
        ))

    return domain_chunks


def _build_conflicts(
    top_chunks: List[dict],
    primary_doc_ids: set,
) -> Dict[str, Any]:
    """
    Single entry point for ALL conflict detection.

    Runs:
    - Numeric contradiction detection    (CL AC 1 - numerical)
    - Semantic divergence detection      (CL AC 1 - semantic)
    - Safety requirement conflicts       (CL AC 1 - safety)
    - Procedural step conflicts          (CL AC 1 - procedural)

    Returns a single unified dict:
    {
      "numeric": [...],        # existing numeric conflict format
      "semantic": {            # CL AC 2 - side-by-side, metadata, visual warnings
        "total": int,
        "has_critical": bool,
        "summary": { "critical": N, "high": N, "medium": N, "low": N },
        "conflicts": [{ type, severity, visual, comparison, description }]
      },
      "resolutions": [...]     # CL AC 3 - authority ranking + recommendations
    }
    """
    # --- Numeric (existing logic, primary docs only) ---
    numeric_conflicts = _detect_numeric_conflicts(top_chunks, top_doc_ids=primary_doc_ids)

    # --- Semantic / Safety / Procedural (new logic, primary docs only) ---
    primary_chunks = [
        ch for ch in top_chunks
        if (ch.get("payload", {}).get("document_id") or ch.get("document_id"))
        in primary_doc_ids
    ]
    domain_chunks = _chunks_to_domain(primary_chunks)

    # Need at least 2 distinct documents for cross-doc detection
    unique_doc_ids = {dc.doc_id for dc in domain_chunks}
    if len(unique_doc_ids) < 2:
        return {
            "numeric":     numeric_conflicts,
            "semantic":    _conflict_presenter.present([]),
            "resolutions": [],
        }

    detected    = _conflict_detector.detect(domain_chunks)   # CL AC 1
    presented   = _conflict_presenter.present(detected)      # CL AC 2
    resolutions = _conflict_resolver.resolve(detected)       # CL AC 3

    return {
        "numeric":     numeric_conflicts,
        "semantic":    presented,
        "resolutions": resolutions,
    }


# --------------------------------------------------
# Heuristic Confidence
# --------------------------------------------------

def _calculate_confidence(
    answer: str,
    sources: List[Dict[str, Any]],
    conflicts: List[Dict[str, Any]],
) -> float:
    """
    Heuristic confidence score in [0.05, 1.0].

    Components:
    - source_strength    : sum of contribution% / 100, capped at 0.90
    - citation_adjustment: +0.05 if cited, -0.20 if uncited
    - length_penalty     : -0.10 if answer < 50 words (LLM self-censored)
    - conflict_penalty   : -0.15 per conflict, max -0.40
    """
    if not answer or answer.startswith("Insufficient information"):
        return 0.10
    if not sources:
        return 0.20

    source_strength = min(
        sum(float(s.get("contribution_percentage", 0)) for s in sources) / 100.0,
        0.90,
    )
    citation_adjustment = 0.05 if _has_any_citations(answer) else -0.20
    length_penalty = 0.10 if len(answer.split()) < 50 else 0.0
    conflict_penalty = min(0.15 * len(conflicts), 0.4) if conflicts else 0.0

    confidence = source_strength + citation_adjustment - length_penalty - conflict_penalty
    return round(max(min(confidence, 1.0), 0.05), 2)


# --------------------------------------------------
# LLM-evaluated Confidence
# --------------------------------------------------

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
    Ask the LLM to evaluate how well the answer is supported by the context.
    Rerank/vector scores are passed as weak hints only.
    """
    ans = (answer or "").strip()

    if ans == DEFAULT_NO_RESULTS_MESSAGE:
        return {
            "confidence_score": 0.10,
            "confidence_label": "LOW",
            "confidence_reason": "Answer not explicitly supported by retrieved context.",
            "evidence_refs": [],
        }

    briefs = [
        {"ref": f"[{i}]", **_chunk_meta_brief(c)}
        for i, c in enumerate(top_chunks or [], start=1)
    ]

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
- evidence_refs: list of context refs supporting the answer, e.g. ["[1]", "[3]"]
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

        score = round(max(0.0, min(1.0, float(obj.get("confidence_score", 0.0)))), 2)
        label = (obj.get("confidence_label") or _label_from_score(score)).strip().upper()
        if label not in ("LOW", "MEDIUM", "HIGH"):
            label = _label_from_score(score)

        reason = (obj.get("confidence_reason") or "").strip()[:240]
        refs = obj.get("evidence_refs") or []
        if not isinstance(refs, list):
            refs = []

        return {
            "confidence_score": score,
            "confidence_label": label,
            "confidence_reason": reason or "Confidence based on evidence support in retrieved context.",
            "evidence_refs": refs[:6],
        }

    except Exception:
        logger.exception("LLM confidence evaluation failed; using heuristic fallback")
        return {
            "confidence_score": 0.45,
            "confidence_label": "MEDIUM",
            "confidence_reason": "Confidence evaluation failed; returning conservative estimate.",
            "evidence_refs": [],
        }


# --------------------------------------------------
# LLM wrapper
# --------------------------------------------------

def _llm(prompt: str, temperature: float = 0.2, max_tokens: int = 512) -> str:
    """Thin wrapper so rag_chain calls ask_grok consistently."""
    return ask_grok(prompt=prompt, temperature=temperature, max_tokens=max_tokens)


# --------------------------------------------------
# Intent-routed answer generators
# --------------------------------------------------

def _strict_answer(query: str, context: str) -> str:
    """
    Default answer path: thorough cited prose, no bullet points.
    Every sentence must end with a citation marker [N].
    """
    prompt = f"""
You are a precise technical assistant. Answer using ONLY the numbered context passages below.

The context is formatted as:
  [N] SOURCE: <document name> p.<page>
  <passage text>

STRICT RULES:
1. Write a thorough, complete answer — cover ALL relevant details that relate to the question.
2. Write in plain prose sentences only — NO bullet points, NO numbered lists, NO markdown headers.
3. Every sentence MUST end with citation numbers like [1], [2], [1][3].
   DO NOT write [N] literally — use the actual source number from the context.
   Example: "The pump operates at 415V [2]." or "PPE includes gloves and goggles [1][3]."
   A sentence without a citation will be removed — always include one.
4. Use DIFFERENT [N] numbers for facts from DIFFERENT passages. Do not cite [1] for everything.
5. Only cite passages that are about the SAME equipment or topic as the question.
   Do NOT mix facts from passages about different equipment types.
6. If the context does not contain enough information, reply with exactly:
   Insufficient information in the available documents.

Context:
{context}

Question:
{query}

IMPORTANT: Write [1] or [2], NOT the placeholder [N]. Use real passage numbers.

Answer (thorough cited prose — cite using actual numbers like [1], [2], or [1][2], NOT the letter N):""".strip()

    return _llm(prompt, temperature=0.1, max_tokens=512)


def _count_total_answer(query: str, context: str) -> str:
    """Answer path for count / total / how-many queries."""
    prompt = f"""
You are answering a "how many / total / count" question strictly from the provided context.

The context passages are labelled [N] SOURCE: <document> p.<page>.

Rules:
- Count ONLY items explicitly listed in the context.
- Do NOT infer missing pages or rows.
- If ambiguous, reply exactly:
  Insufficient information in the available documents.
- End your answer sentence with the [N] citation of the passage you counted from.

Context:
{context}

Question:
{query}

Answer in one sentence (cite using [1] or [2], NOT [N]):""".strip()

    return _llm(prompt, temperature=0.0, max_tokens=220)


def _ppe_answer(query: str, context: str) -> str:
    """
    Answer path for PPE / personal protective equipment queries.
    Focuses on listing all PPE items explicitly stated in the context,
    with each item cited to its source passage.
    """
    prompt = f"""
You are a precise safety assistant. The user is asking about Personal Protective Equipment (PPE).

The context passages are labelled [N] SOURCE: <document> p.<page>.

STRICT RULES:
1. List ALL PPE items explicitly mentioned in the relevant context passages.
2. Write in plain prose sentences only — NO bullet points, NO numbered lists.
3. Only include PPE from passages that are relevant to the equipment/task in the question.
4. Every sentence MUST end with citation numbers like [1], [2]. DO NOT write [N] literally.
5. If multiple passages mention the same PPE, cite all of them e.g. [1][3].
6. If the context does not contain PPE information, reply with exactly:
   Insufficient information in the available documents.

Context:
{context}

Question:
{query}

IMPORTANT: Write [1] or [2], NOT the placeholder [N]. Use real passage numbers.

Answer (cite using actual numbers like [1] or [2][3], NOT [N]):""".strip()

    return _llm(prompt, temperature=0.1, max_tokens=512)


def _safety_policy_answer(query: str, context: str) -> str:
    """
    Answer path for safety policy / procedure queries.
    Emphasises citing the specific procedure document and section.
    """
    prompt = f"""
You are a precise safety compliance assistant. The user is asking about a safety policy or procedure.

The context passages are labelled [N] SOURCE: <document> p.<page>.

STRICT RULES:
1. Write a thorough answer covering ALL safety steps, warnings, and requirements in the relevant passages.
2. Write in plain prose sentences only — NO bullet points, NO numbered lists, NO markdown headers.
3. Only use passages that relate to the specific equipment or procedure in the question.
4. Every sentence MUST end with citation numbers like [1], [2]. DO NOT write [N] literally.
5. Explicitly name the document and section when referencing a policy, e.g. "According to [2]...".
6. If the context does not contain enough information, reply with exactly:
   Insufficient information in the available documents.

Context:
{context}

Question:
{query}

IMPORTANT: Write [1] or [2], NOT the placeholder [N]. Use real passage numbers.

Answer (cite using actual numbers like [1] or [2][3], NOT [N]):""".strip()

    return _llm(prompt, temperature=0.1, max_tokens=512)


def _standards_answer(query: str, context: str) -> str:
    """
    Answer path for regulatory standards / compliance queries.
    Lists applicable standards with their codes precisely.
    """
    prompt = f"""
You are a precise regulatory compliance assistant. The user is asking about applicable standards or regulations.

The context passages are labelled [N] SOURCE: <document> p.<page>.

STRICT RULES:
1. List ALL standards, regulations, and codes explicitly mentioned in the relevant context passages.
2. Write in plain prose sentences only — NO bullet points, NO numbered lists.
3. Include the full standard code/number exactly as written (e.g. OSHA 29 CFR 1910.269, NFPA 70E).
4. Every sentence MUST end with citation numbers like [1], [2]. DO NOT write [N] literally.
5. Only include standards from passages relevant to the equipment/topic in the question.
6. If the context does not contain standards information, reply with exactly:
   Insufficient information in the available documents.

Context:
{context}

Question:
{query}

IMPORTANT: Write [1] or [2], NOT the placeholder [N]. Use real passage numbers.

Answer (cite using actual numbers like [1] or [2][3], NOT [N]):""".strip()

    return _llm(prompt, temperature=0.0, max_tokens=512)


def _env_hazards_answer(query: str, context: str) -> str:
    """
    Answer path for environmental / chemical hazard queries.
    Focuses on hazard identification, exposure risks, and handling precautions.
    """
    prompt = f"""
You are a precise environmental health and safety assistant. The user is asking about environmental or chemical hazards.

The context passages are labelled [N] SOURCE: <document> p.<page>.

STRICT RULES:
1. Describe ALL hazards, exposure risks, handling precautions, and disposal requirements
   explicitly mentioned in the relevant context passages.
2. Write in plain prose sentences only — NO bullet points, NO numbered lists.
3. Only use passages relevant to the specific hazardous substance or equipment in the question.
4. Every sentence MUST end with citation numbers like [1], [2]. DO NOT write [N] literally.
5. If the context does not contain hazard information, reply with exactly:
   Insufficient information in the available documents.

Context:
{context}

Question:
{query}

IMPORTANT: Write [1] or [2], NOT the placeholder [N]. Use real passage numbers.

Answer (cite using actual numbers like [1] or [2][3], NOT [N]):""".strip()

    return _llm(prompt, temperature=0.1, max_tokens=512)


# --------------------------------------------------
# Empty-response helper
# --------------------------------------------------

def _empty_response(message: str) -> Dict[str, Any]:
    return {
        "answer": message,
        "confidence_score": 0.10,
        "confidence_label": "LOW",
        "confidence_reason": message,
        "evidence_refs": [],
        "sources": [],
        "citations": [],
        "conflicts": [],
        # "highlighted_pdf_url": None,
        "metadata": {
            "status": "no_results",
            "retrieved": 0,
            "reranked": 0,
            "cited": 0,
            "duration_seconds": 0.0,
        },
    }





def _build_memory_prefix(session_id: str, current_query: str) -> str:
    """
    Build short-term conversational memory prefix.
    Injects last N messages into the query before retrieval.
    """

    history = get_last_messages(session_id, limit=6)
    if not history:
        return current_query

    conversation_block = []
    for msg in history:
        role = msg["role"]
        content = msg["content"]
        if role == "user":
            conversation_block.append(f"User: {content}")
        else:
            conversation_block.append(f"Assistant: {content}")

    conversation_text = "\n".join(conversation_block)

    return f"""
Previous conversation:
{conversation_text}

Current question:
{current_query}
""".strip()


# --------------------------------------------------
# MAIN RAG PIPELINE
# --------------------------------------------------

def rag_answer(query: str,checkq:str) -> Dict[str, Any]:
    start_total = time.perf_counter()

    # Guard: empty query
   # Guard: empty query
    q = (query or "").strip()
    if not q:
        return _empty_response("Please provide a question.")
    
    # Guard: very short query without clear meaning
    # Likely a typo, incomplete thought, or test query
    if len(q) <= 3 and not any(kw in q.lower() for kw in ['ppe', 'oil', 'gas', 'sf6']):
        return {
            "answer": "I didn't quite catch that. Could you please provide a complete question about equipment, safety procedures, or technical specifications?",
            "confidence_score": 0.0,
            "confidence_label": "LOW",
            "confidence_reason": "Query too short to process",
            "evidence_refs": [],
            "heuristic_confidence_score": 0.0,
            "sources": [],
            "citations": [],
            "conflicts": [],
            # "highlighted_pdf_url": None,
            "metadata": {
                "status": "invalid_query",
                "intent": "UNCLEAR",
                "retrieved": 0,
                "expanded": 0,
                "reranked": 0,
                "cited": 0,
                "duration_seconds": 0.0,
            },
        }
    
    # Guard: conversational query (greeting, small talk, etc.)
    # Route to friendly response instead of RAG pipeline

    if _is_conversational_query(checkq):
        conversational_answer = _conversational_response(q)
        return {
            "answer": conversational_answer,
            "confidence_score": 1.0,
            "confidence_label": "HIGH",
            "confidence_reason": "Conversational response",
            "evidence_refs": [],
            "heuristic_confidence_score": 1.0,
            "sources": [],
            "citations": [],
            "conflicts": [],
            # "highlighted_pdf_url": None,
            "metadata": {
                "status": "success",
                "intent": "CONVERSATIONAL",
                "retrieved": 0,
                "expanded": 0,
                "reranked": 0,
                "cited": 0,
                "duration_seconds": 0.0,
            },
        }
    result: Dict[str, Any] = {
        "answer": "",
        "confidence_score": 0.0,
        "confidence_label": "LOW",
        "confidence_reason": "",
        "evidence_refs": [],
        "heuristic_confidence_score": 0.0,
        "sources": [],
        "citations": [],
        "conflicts": [],
        # "highlighted_pdf_url": None,
        "metadata": {
            "status": "error",
            "intent": "",
            "retrieved": 0,
            "reranked": 0,
            "cited": 0,
            "duration_seconds": 0.0,
        },
    }

    try:
        # 0 Intent Detection
        intent_result = detect_intent(q)
        intent = intent_result.intent
        logger.info(
            "Query intent detected",
            extra={"query": q, "intent": intent, "reason": intent_result.reason},
        )

        # 1 Dense Retrieval
        candidates = hybrid_retrieve(query=q, limit=DEFAULT_RETRIEVAL_K)
        if not candidates:
            return _empty_response(DEFAULT_NO_RESULTS_MESSAGE)

        result["metadata"]["retrieved"] = len(candidates)

        # 2 First Rerank
        top_chunks = rerank(
            query=q,
            chunks=candidates,
            top_k=RERANKER_TOP_K,
            min_score_threshold=RERANKER_MIN_SCORE,
            batch_size=RERANKER_BATCH_SIZE,
            return_scores=True,
        )
        if not top_chunks:
            return _empty_response(DEFAULT_NO_RESULTS_MESSAGE)

        # 3 Capture primary doc ids BEFORE graph expansion
        # This snapshot ensures conflict detection only fires on documents
        # the reranker judged relevant, not on loosely related expanded docs.
        primary_doc_ids: set = {
            ch.get("payload", {}).get("document_id")
            for ch in top_chunks
            if ch.get("payload", {}).get("document_id")
        }
        top_doc_ids = primary_doc_ids  # alias used by expansion query below

        # 4 Relationship Graph Expansion
        related_chunks: List[Dict[str, Any]] = []
        if top_doc_ids:
            related_doc_ids = fetch_related_document_ids(list(top_doc_ids))
            if related_doc_ids:
                query_vector = embed_query(q)
                graph_hits = qdrant_client.search(
                    collection_name=QDRANT_COLLECTION,
                    query_vector=query_vector,
                    limit=15,
                    with_payload=True,
                    query_filter={
                        "must": [
                            {"key": "document_id", "match": {"any": related_doc_ids}}
                        ]
                    },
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

        # 5 Merge, Deduplicate, Second Rerank
        if related_chunks:
            merged = top_chunks + related_chunks
            unique: Dict[str, Any] = {}
            for ch in merged:
                unique[ch["content_hash"]] = ch
            top_chunks = rerank(
                query=q,
                chunks=list(unique.values()),
                top_k=RERANKER_TOP_K,
                min_score_threshold=RERANKER_MIN_SCORE,
                batch_size=RERANKER_BATCH_SIZE,
                return_scores=True,
            )

        result["metadata"]["reranked"] = len(top_chunks)

        # 6 Metadata Fetch
        content_hashes = [
            ch.get("payload", {}).get("content_hash") or ch.get("content_hash")
            for ch in top_chunks
        ]
        metadata_list = fetch_metadata_by_hashes(content_hashes)
        metadata_map = {m["content_hash"]: m for m in metadata_list}

        # 7 Build Context
        context, contribution_map = _build_context_with_refs(
            top_chunks, DEFAULT_CONTEXT_MAX_CHARS
        )
        if not context:
            return _empty_response(DEFAULT_NO_RESULTS_MESSAGE)

        # 8 Conflict Detection (primary docs only, pre-expansion ids)
        # 8 Conflict Detection — numeric + semantic + safety + procedural (CL AC 1,2,3)
        conflicts = _build_conflicts(top_chunks, primary_doc_ids)

        # 9 Format Citations for Frontend
        sources = format_citations_frontend(
            chunks=top_chunks,
            metadata_map=metadata_map,
        )
        for src in sources:
            src["contribution_percentage"] = contribution_map.get(
                src.get("content_hash"), 0.0
            )
        result["metadata"]["cited"] = len(sources)

        # 10 Intent-Routed LLM Generation
        # Each intent has a tailored prompt optimised for that query type.
        # INTENT_FACT is the default for general factual questions.
        if intent == INTENT_COUNT_TOTAL:
            answer_raw = _count_total_answer(q, context)
        elif intent == INTENT_PPE:
            answer_raw = _ppe_answer(q, context)
        elif intent == INTENT_SAFETY_POLICY:
            answer_raw = _safety_policy_answer(q, context)
        elif intent == INTENT_STANDARDS:
            answer_raw = _standards_answer(q, context)
        elif intent == INTENT_ENV_HAZARDS:
            answer_raw = _env_hazards_answer(q, context)
        else:
            # INTENT_FACT, INTENT_EQUIPMENT_ID, INTENT_PURPOSE_COMMISSION,
            # INTENT_CLASSIFICATION_APPROVAL and any unrecognised intents
            # all use the general strict answer path.
            answer_raw = _strict_answer(q, context)

        answer_clean = _strip_urls(answer_raw or "").strip()
        answer_clean = _remove_non_cited_sentences(answer_clean)
        answer_clean = _remove_contradictory_insufficiency(answer_clean)

        if not _has_any_citations(answer_clean):
            answer_clean = DEFAULT_NO_RESULTS_MESSAGE

        # 11 Conflict Injection
        # 11 Conflict Injection into answer text
        has_numeric   = bool(conflicts["numeric"])
        has_semantic  = conflicts["semantic"].get("has_critical") or \
                        conflicts["semantic"].get("total", 0) > 0

        if has_numeric or has_semantic:
            conflict_lines    = []
            resolution_lines  = []

            # Numeric conflicts
            for c in conflicts["numeric"]:
                conflict_lines.append(
                    "- Conflict detected for **'{}'**: found values {}".format(
                        c["field"], ", ".join(c["conflicting_values"])
                    )
                )
                resolution_lines.append(
                    "- **{}**: recommended value based on majority agreement -> **{}**".format(
                        c["field"], c["recommended_value"]
                    )
                )

            # Semantic / Safety / Procedural conflicts (CL AC 1)
            seen_conflict_descs: set = set()
            for c in conflicts["semantic"].get("conflicts", []):
                desc = c.get("description", "")
                if desc in seen_conflict_descs:
                    continue
                seen_conflict_descs.add(desc)
                severity = c.get("severity", "").upper()
                icon     = c.get("visual", {}).get("icon", "⚠️")
                desc     = c.get("description", "")
                src_a    = c.get("comparison", {}).get("document_a", {}).get("metadata", {}).get("source", "Doc A")
                src_b    = c.get("comparison", {}).get("document_b", {}).get("metadata", {}).get("source", "Doc B")
                conflict_lines.append(
                    f"- {icon} [{severity}] {desc} (between '{src_a}' and '{src_b}')"
                )

            # Resolutions from authority ranking (CL AC 3)
            for r in conflicts["resolutions"]:
                res = r.get("resolution", {})
                action = res.get("recommended_action", "")
                if action:
                    resolution_lines.append(f"- {action}")

            conflict_block = (
                "\n\n⚠️ WARNING: Conflicting Information Detected\n\n"
                + "\n".join(conflict_lines)
                + "\n\nRecommended resolutions:\n"
                + "\n".join(resolution_lines)
            )
            answer_clean = answer_clean #+ conflict_block #commenting it for now for demo(removing the warning part)

        # 12 Confidence Scoring
        heuristic_score = _calculate_confidence(
            answer=answer_clean,
            sources=sources,
            conflicts=conflicts["numeric"],  # expects a list
        )
        llm_conf = _llm_confidence_using_scores(
            query=q,
            context=context,
            answer=answer_clean,
            top_chunks=top_chunks,
        )

        total_duration = time.perf_counter() - start_total

        result.update({
            "answer": answer_clean,
            "confidence_score": llm_conf["confidence_score"],
            "confidence_label": llm_conf["confidence_label"],
            "confidence_reason": llm_conf["confidence_reason"],
            "evidence_refs": llm_conf.get("evidence_refs", []),
            "heuristic_confidence_score": heuristic_score,
            "sources": sources,
            "citations": sources,  # backward-compat alias
            "conflicts": conflicts,
            # "highlighted_pdf_url": None,
            "metadata": {
                "status": "success",
                "intent": intent,
                # retrieved  = initial dense retrieval count (before expansion)
                # expanded   = graph-expansion chunks added (0 if no expansion)
                # reranked   = final chunks after all reranking (used for answer)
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
        result["metadata"]["duration_seconds"] = round(
            time.perf_counter() - start_total, 3
        )
        return result
    
def rag_answer_with_memory(query: str, session_id: str) -> Dict[str, Any]:
    """
    Conversational RAG wrapper.
    - Stores user message
    - Injects memory
    - Calls main rag_answer
    - Stores assistant response
    """

    # 1️⃣ Store user message
    insert_chat_message(session_id, "user", query)

    # 2️⃣ Build memory-enhanced query
    enhanced_query = _build_memory_prefix(session_id, query)

    # 3️⃣ Call your existing RAG pipeline
    result = rag_answer(enhanced_query,query)

    # 4️⃣ Store assistant response
    insert_chat_message(session_id, "assistant", result.get("answer", ""))

    return result