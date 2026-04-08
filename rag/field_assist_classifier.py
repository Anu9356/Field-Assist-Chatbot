"""
rag/field_assist_classifier.py

Classifies whether an incoming query should be routed to the
Field Assist database (via n8n tool-calling workflow) or handled
by the existing RAG vector pipeline.

Routing decision:
  DB_TOOL  → send to n8n → PostgreSQL → structured answer
  RAG      → existing hybrid_retrieve + rerank + LLM pipeline

Classification strategy:
  1. LLM classifier (primary)   — uses ask_grok_json, fast + accurate
  2. Regex classifier (fallback) — fires if LLM call fails or times out

Import and call in rag_chain.py:

    from rag.field_assist_classifier import classify_query, ROUTE_DB, ROUTE_RAG
    route = classify_query(query)
    if route == ROUTE_DB:
        # send to n8n
    else:
        # existing RAG pipeline
"""

import re
from typing import Literal
from api.logger import get_logger
from llm.grok_client import ask_grok_json

logger = get_logger("rag.field_assist_classifier")

# Route constants — import these in rag_chain.py
ROUTE_DB  = "DB_TOOL"
ROUTE_RAG = "RAG"

RouteType = Literal["DB_TOOL", "RAG"]


# ─────────────────────────────────────────────────────────────────────────────
# LLM classifier  (primary)
# ─────────────────────────────────────────────────────────────────────────────

_LLM_PROMPT_TEMPLATE = """You are a query router for a field technician application.

Decide if the query is asking about STRUCTURED JOB DATA or TECHNICAL DOCUMENTATION.

STRUCTURED JOB DATA → route = DB_TOOL:
- ANY query related to INVENTORY (checking inventory data in the DB, stock levels, warehouse bins, suppliers, etc.)
- Work orders (WO IDs, status, assigned jobs, scheduled dates)
- Procedure steps, tools, or PPE for a specific work order or procedure
- Equipment assets at a specific site or location
- Spare parts availability in warehouse for a specific asset
- Part numbers, descriptions, specifications for components
- Component replacement (seal kit, bearing, filter, gasket etc.)
- Bin number or warehouse pickup address for a part
- Stock check: "Do I have a spare X for asset Y?"
- "What is the part number for X on asset Y?"
- "Can I pick up X today from warehouse?"
- Materials required for a job
- Which technician is assigned to what job
- Site or location information (substations, switching stations)
- Comparing procedures across locations (e.g. bushfire zone vs standard)
- Historical jobs, past maintenance records for equipment

TECHNICAL DOCUMENTATION → route = RAG:
- How equipment works (theory, principles)
- Safety standards, regulations, compliance
- Manufacturer manuals, specs, datasheets
- Arc flash calculations, SF6 gas properties
- General maintenance best practices
- Diagrams, schematics, wiring drawings
- Training material, certification requirements

Respond ONLY with valid JSON:
{{"route": "DB_TOOL", "reason": "one short sentence"}}
or
{{"route": "RAG", "reason": "one short sentence"}}

Conversation context and current query:
{query}
"""


def _classify_via_llm(query: str) -> RouteType | None:
    """
    Returns ROUTE_DB or ROUTE_RAG if LLM responds correctly.
    Returns None if the call fails or returns garbage — fallback to regex.
    """
    prompt = _LLM_PROMPT_TEMPLATE.format(query=query)
    try:
        # ask_grok_json signature: (prompt, temperature, max_tokens) → dict
        data = ask_grok_json(
            prompt=prompt,
            temperature=0.0,
            max_tokens=80,
        )

        route  = (data.get("route") or "").strip().upper()
        reason = data.get("reason", "")

        if route == "DB_TOOL":
            logger.info(f"LLM → DB_TOOL | {reason}")
            return ROUTE_DB
        if route == "RAG":
            logger.info(f"LLM → RAG | {reason}")
            return ROUTE_RAG

        logger.warning(f"LLM returned unexpected route value: '{route}' — falling back to regex")
        return None

    except Exception as exc:
        logger.warning(f"LLM classifier failed ({exc}) — falling back to regex")
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Regex classifier  (fallback)
# ─────────────────────────────────────────────────────────────────────────────

# Patterns that strongly indicate a DB / structured-data question
_DB_PATTERNS: list[re.Pattern] = [
    # Work order references  e.g. WO1, WO-14, wo 4
    re.compile(r'\bwo[\s\-]?\d+\b', re.IGNORECASE),
    re.compile(r'\bwork\s+order', re.IGNORECASE),

    # Procedure references  e.g. PT001, PT-002
    re.compile(r'\bpt[\s\-]?\d+\b', re.IGNORECASE),
    re.compile(r'\bprocedure\s+(template|step|id|for)', re.IGNORECASE),

    # Steps / tools / PPE for a job
    re.compile(r'\b(steps?|instructions?)\s+for\s+(wo|work\s*order|job)', re.IGNORECASE),
    re.compile(r'\b(tools?|equipment)\s+(needed|required|for)\s+(wo|this\s+job|the\s+job)', re.IGNORECASE),
    re.compile(r'\bppe\s+(for|required|needed)\s+(wo|this|the)', re.IGNORECASE),
    re.compile(r'\bwhat\s+(ppe|tools?|steps?|materials?)\s+(do\s+i|should\s+i|are\s+needed)', re.IGNORECASE),

    # Inventory / stock
    re.compile(r'\b(in\s+stock|stock\s+level|low\s+stock|inventory)', re.IGNORECASE),
    re.compile(r'\b(warehouse|bin\s+number|supplier)', re.IGNORECASE),
    re.compile(r'\bhow\s+many\s+.{0,30}(left|available|in\s+stock)', re.IGNORECASE),
    re.compile(r'\bdo\s+we\s+have\s+enough', re.IGNORECASE),

    # Assignments / scheduling
    re.compile(r"\b(bob|carlos|assignee|technician|who\s+is\s+assigned)", re.IGNORECASE),
    re.compile(r'\b(today\'?s?|tomorrow\'?s?|scheduled)\s+(jobs?|work\s*orders?|tasks?)', re.IGNORECASE),
    re.compile(r'\bassigned\s+to\b', re.IGNORECASE),
    re.compile(r'\bmy\s+(jobs?|work\s*orders?|tasks?)\b', re.IGNORECASE),

    # Equipment assets at locations
    re.compile(r'\b(cb|ds|pr|eq)[\s\-]?\d+\b', re.IGNORECASE),   # CB-14, DS-03, EQ005
    re.compile(r'\b(substation|switching\s+station)\b', re.IGNORECASE),
    re.compile(r'\b(location|site)\s+(id|code|abcde|fghij|klmno)', re.IGNORECASE),
    re.compile(r'\bklmno|abcde|fghij\b', re.IGNORECASE),          # raw location IDs

    # Bushfire / location override pattern
    re.compile(r'\bbushfire\s+zone\b', re.IGNORECASE),
    re.compile(r'\blocation[\s\-]?(override|specific)\b', re.IGNORECASE),

    # Materials for a job
    re.compile(r'\bmaterials?\s+(for|required|needed)', re.IGNORECASE),
    re.compile(r'\bsf6\s+(cylinder|refill|stock)', re.IGNORECASE),

    # Status queries
    re.compile(r'\b(status|priority)\s+of\s+(wo|work\s*order)', re.IGNORECASE),
    re.compile(r'\bopen\s+work\s*orders?\b', re.IGNORECASE),
    re.compile(r'\b(completed|cancelled|in\s+progress)\s+jobs?\b', re.IGNORECASE),

    # Parts lookup
    re.compile(r'\bpart\s*(number|no|#)?\b', re.IGNORECASE),
    re.compile(r'\bspare\s*part\b', re.IGNORECASE),
    re.compile(r'\b(seal\s*kit|bearing|impeller|gasket|coupling|filter|belt|valve)\b', re.IGNORECASE),
    re.compile(r'\bdo\s+i\s+have\s+.{0,30}(spare|part|stock)\b', re.IGNORECASE),
    re.compile(r'\breplace\s+.{0,20}component\b', re.IGNORECASE),
    re.compile(r'\b(available|in\s+stock).{0,20}(part|component|spare)\b', re.IGNORECASE),
    re.compile(r'\bwarehouse\s+address\b', re.IGNORECASE),
    re.compile(r'\bpick\s+up\b', re.IGNORECASE),
    re.compile(r'\bbin\s*(number|no)?\b', re.IGNORECASE),
]

# Patterns that strongly indicate a RAG / document question
# These override DB patterns when matched — prevents false positives
_RAG_OVERRIDE_PATTERNS: list[re.Pattern] = [
    re.compile(r'\b(how\s+does|what\s+is|explain|define|theory|principle)', re.IGNORECASE),
    re.compile(r'\b(standard|regulation|compliance|certification|IEC|IEEE|AS/NZS)', re.IGNORECASE),
    re.compile(r'\b(manual|datasheet|specification|schematic|diagram|wiring|drawing)', re.IGNORECASE),
    re.compile(r'\barc\s+flash\s+(calculation|boundary|energy|rating)', re.IGNORECASE),
    re.compile(r'\bsf6\s+(gas|properties|pressure\s+rating|handling)', re.IGNORECASE),
    re.compile(r'\b(training|certification|theory|best\s+practice)', re.IGNORECASE),
]


def _classify_via_regex(query: str) -> RouteType:
    """
    Rule-based fallback.
    Checks RAG override patterns first, then DB patterns.
    Defaults to RAG if nothing matches.
    """
    q = (query or "").strip()

    # If any RAG override fires → definitely RAG (even if DB patterns also fire)
    for pat in _RAG_OVERRIDE_PATTERNS:
        if pat.search(q):
            logger.info(f"Regex → RAG (override pattern: {pat.pattern[:40]})")
            return ROUTE_RAG

    # Count DB pattern hits — require at least 1 clear hit
    db_hits = sum(1 for pat in _DB_PATTERNS if pat.search(q))
    if db_hits >= 1:
        logger.info(f"Regex → DB_TOOL ({db_hits} pattern(s) matched)")
        return ROUTE_DB

    logger.info("Regex → RAG (no DB patterns matched, defaulting to RAG)")
    return ROUTE_RAG


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def classify_query(query: str) -> RouteType:
    """
    Classify query as DB_TOOL or RAG.

    Strategy:
      1. Try LLM classifier (ask_grok_json)
      2. If LLM fails → regex fallback

    Args:
        query: the raw user query string

    Returns:
        ROUTE_DB  ("DB_TOOL") — route to n8n / PostgreSQL
        ROUTE_RAG ("RAG")     — route to existing RAG pipeline
    """
    if not query or not query.strip():
        return ROUTE_RAG

    # Step 1 — LLM
    llm_result = _classify_via_llm(query)
    if llm_result is not None:
        return llm_result

    # Step 2 — Regex fallback
    return _classify_via_regex(query)