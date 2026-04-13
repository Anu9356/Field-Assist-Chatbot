"""
rag/field_assist_classifier.py

Classifies an incoming query as either:

  DB_TOOL  →  send to the n8n Tool-Calling Workflow
               (the n8n AI Agent there picks the right sub-tool:
                work_order_tool | historical_job_tool | inventory_lookup_tool)

  RAG      →  existing hybrid_retrieve + rerank + LLM pipeline

Classification strategy:
  1. LLM classifier  (primary)  — uses ask_grok_json, fast + accurate
  2. Regex classifier (fallback) — fires if LLM call fails or times out

Import in rag_chain.py:

    from rag.field_assist_classifier import classify_query, ROUTE_DB, ROUTE_RAG

    route = classify_query(query)
    if route == ROUTE_DB:
        # POST to n8n tool-calling workflow
    else:
        # existing RAG pipeline
"""

import re
from typing import Literal
from api.logger import get_logger
from llm.grok_client import ask_grok_json

logger = get_logger("rag.field_assist_classifier")

# ── Route constants ────────────────────────────────────────────────────────────
ROUTE_DB  = "DB_TOOL"
ROUTE_RAG = "RAG"

RouteType = Literal["DB_TOOL", "RAG"]


# ─────────────────────────────────────────────────────────────────────────────
# LLM classifier  (primary)
# ─────────────────────────────────────────────────────────────────────────────

_LLM_SYSTEM_PROMPT = """You are a query router for a field technician mobile application.

Decide whether the user's query should go to the DATABASE TOOL or the RAG PIPELINE.

════════════════════════════════════════════════
DATABASE TOOL  →  route = "DB_TOOL"
════════════════════════════════════════════════
Send here when the user is asking about LIVE or HISTORICAL OPERATIONAL DATA stored
in the company database. This covers three categories:

  A) WORK ORDERS (current / upcoming)
     • Work order list, status, priority, scheduled date
     • Steps or procedure for a specific WO or procedure template (PT001, etc.)
     • Tools, PPE, or materials required for a specific job
     • Equipment details linked to an active work order
     • Which technician is assigned, site/location of a job
     • "My jobs today", "what am I scheduled for", "open work orders"
     • Location-specific overrides (e.g. bushfire zone procedure)

  B) HISTORICAL JOBS (past / completed)
     • Past maintenance or inspection records for equipment
     • Previous issues encountered, resolution summaries
     • Failed job outcomes, recurring problems
     • Jobs done in a specific past period ("last month", "last year")
     • "What happened last time we serviced X?", "how many times has Y failed?"

  C) INVENTORY / PARTS / WAREHOUSE
     • Finding the part number for a component on a piece of equipment
     • Checking if a spare part is available / in stock
     • Stock levels, bin numbers, warehouse pickup address
     • Part specifications from the inventory database
     • Reserving a part, requesting pickup
     • Alternative or substitute parts
     • "Do we have a spare X for asset Y?"

════════════════════════════════════════════════
RAG PIPELINE  →  route = "RAG"
════════════════════════════════════════════════
Send here when the user is asking about TECHNICAL DOCUMENTATION, THEORY, OR STANDARDS
that live in uploaded manuals, PDFs, Word documents, or reference files. This covers:

  • How equipment works (theory, operating principles)
  • Safety standards, regulations, compliance (OSHA, IEC, IEEE, AS/NZS)
  • Manufacturer manuals, equipment datasheets, specifications from documents
  • Arc flash calculations, boundaries, incident energy ratings
  • SF6 gas properties, handling, pressure ratings (theory)
  • Refrigerants, cooling theory, HVAC principles
  • General maintenance best practices (not tied to a specific live WO)
  • Diagrams, schematics, single-line drawings, wiring drawings
  • LOTO procedures from safety manuals (general, not job-specific)
  • MERV filter ratings, airflow specs from documents
  • Training material, certification requirements
  • Noise levels, dry weight, torque specs, vibration limits from reference docs
  • Minimum safe distances, PPE requirements from safety standards documents

════════════════════════════════════════════════
KEY DISAMBIGUATION EXAMPLES
════════════════════════════════════════════════
"What PPE do I need for WO-14?"                   → DB_TOOL  (specific WO, live data)
"What PPE is required for breaker racking?"        → RAG      (from safety manual)

"What is the part number for the seal kit on CB-14?" → DB_TOOL (inventory lookup)
"What is the torque spec for the drain plug?"        → RAG     (from service procedure doc)

"What are the steps for my job today?"              → DB_TOOL  (WO procedure, live)
"What are the five safety rules for substation work?" → RAG    (from safety manual)

"What work was done on CB-14 last month?"           → DB_TOOL  (historical job record)
"How does a circuit breaker work?"                  → RAG      (theory / manual)

"Do we have a spare bearing in stock?"              → DB_TOOL  (inventory)
"What is acceptable vibration RMS limit?"           → RAG      (from service doc)

"Is SF6 cylinder available in warehouse?"           → DB_TOOL  (inventory stock)
"What are SF6 gas properties?"                      → RAG      (theory / manual)

Respond ONLY with valid JSON — no extra text:
{"route": "DB_TOOL", "reason": "one short sentence"}
or
{"route": "RAG", "reason": "one short sentence"}
"""


def _classify_via_llm(query: str) -> RouteType | None:
    """
    Returns ROUTE_DB or ROUTE_RAG on success, None on failure (triggers regex fallback).
    """
    prompt = f"{_LLM_SYSTEM_PROMPT}\n\nUser query:\n{query}"
    try:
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
#
# Design principles:
#
#   DB patterns are SPECIFIC — they reference job identifiers, operational
#   keywords, or named database entities (WO IDs, asset IDs, technician names).
#
#   RAG override patterns are SPECIFIC — they reference documentation artifacts,
#   standards codes, or named physical constants from manuals.
#
#   Generic question words ("what is", "how do I", "explain") are intentionally
#   NOT used as RAG signals — they appear in both DB and RAG queries equally and
#   caused the majority of mis-routing in the previous classifier.


# ── DB patterns ────────────────────────────────────────────────────────────────
# Any match → candidate for DB_TOOL (still checked against RAG overrides first)

_DB_PATTERNS: list[re.Pattern] = [

    # Work order identifiers
    re.compile(r'\bwo[\s\-]?\d+\b', re.IGNORECASE),                           # WO-14, WO1
    re.compile(r'\bwork[\s\-]?order\b', re.IGNORECASE),
    re.compile(r'\bpt[\s\-]?\d+\b', re.IGNORECASE),                           # PT001, PT-002
    re.compile(r'\bprocedure\s+(template|for\s+wo|id|number)\b', re.IGNORECASE),

    # Current job / scheduling
    re.compile(r"\bmy\s+(jobs?|work[\s\-]?orders?|tasks?|schedule)\b", re.IGNORECASE),
    re.compile(r"\b(today'?s?|tomorrow'?s?|this\s+week'?s?)\s+(jobs?|work[\s\-]?orders?|tasks?)\b", re.IGNORECASE),
    re.compile(r'\b(open|assigned|scheduled|active|pending)\s+work[\s\-]?orders?\b', re.IGNORECASE),
    re.compile(r'\bwhat\s+(am\s+i|are\s+my|do\s+i\s+have)\s+.{0,20}(scheduled|assigned|today)\b', re.IGNORECASE),
    re.compile(r'\bassigned\s+to\s+(me|us|him|her|them|\w+)\b', re.IGNORECASE),

    # Steps / tools / PPE scoped to a specific WO (must have WO anchor)
    re.compile(r'\b(steps?|procedure)\s+for\s+(wo|work[\s\-]?order|my\s+job|this\s+job|the\s+job)\b', re.IGNORECASE),
    re.compile(r'\b(tools?|ppe|materials?)\s+(for|needed\s+for|required\s+for)\s+(wo|work[\s\-]?order|my\s+job|this\s+job)\b', re.IGNORECASE),
    re.compile(r'\bwhat\s+(ppe|tools?|materials?|steps?)\s+do\s+i\s+need\s+for\b', re.IGNORECASE),
    re.compile(r'\bwhat\s+do\s+i\s+need\s+(for|to\s+bring)\b', re.IGNORECASE),

    # Equipment asset IDs
    re.compile(r'\b(cb|ds|pr|eq)[\s\-]?\d+\b', re.IGNORECASE),                # CB-14, EQ005
    re.compile(r'\b(substation|switching\s+station)\b', re.IGNORECASE),
    re.compile(r'\blocation[\s\-]?(id|code|override|specific)\b', re.IGNORECASE),
    re.compile(r'\bklmno\b|\babcde\b|\bfghij\b', re.IGNORECASE),              # raw location IDs
    re.compile(r'\bbushfire\s+zone\b', re.IGNORECASE),

    # Work order status
    re.compile(r'\b(status|priority)\s+of\s+(wo|work[\s\-]?order)\b', re.IGNORECASE),
    re.compile(r'\b(completed|cancelled|in[\s\-]progress|closed)\s+(jobs?|work[\s\-]?orders?)\b', re.IGNORECASE),

    # Historical job queries
    re.compile(r'\b(job\s+history|past\s+jobs?|previous\s+jobs?|maintenance\s+history)\b', re.IGNORECASE),
    re.compile(r'\blast\s+time\s+(we|i|it)\s+(serviced?|inspected?|maintained?|worked\s+on)\b', re.IGNORECASE),
    re.compile(r'\b(last|past)\s+(month|year|quarter|week)\b.{0,50}(job|work|maintenance|inspection|service)\b', re.IGNORECASE),
    re.compile(r'\b(maintenance|inspection|service)\b.{0,50}\b(last|past)\s+(month|year|quarter|week)\b', re.IGNORECASE),
    re.compile(r'\bhow\s+many\s+times\s+has\b', re.IGNORECASE),
    re.compile(r'\b(issues?|problems?|failures?)\s+(encountered|reported|found|logged)\b', re.IGNORECASE),
    re.compile(r'\bresolution\s+summar', re.IGNORECASE),
    re.compile(r'\brecurring\s+(issues?|problems?|failures?|faults?)\b', re.IGNORECASE),
    re.compile(r'\bwhat\s+happened\s+(last|when|before|previously)\b', re.IGNORECASE),
    re.compile(r'\bfailed\s+jobs?\b', re.IGNORECASE),
    re.compile(r'\bhistorical\s+(jobs?|records?|data|maintenance)\b', re.IGNORECASE),

    # Inventory / parts / warehouse
    re.compile(r'\bpart[\s\-]?(number|no\.?|#)\b', re.IGNORECASE),
    re.compile(r'\bspare[\s\-]?part\b', re.IGNORECASE),
    re.compile(r'\b(in[\s\-]stock|out[\s\-]of[\s\-]stock|stock\s+level|low\s+stock)\b', re.IGNORECASE),
    re.compile(r'\bdo\s+(we|i|you)\s+have\s+.{0,30}(spare|part|stock|available)\b', re.IGNORECASE),
    re.compile(r'\bis\s+.{0,20}available\s+in\s+(the\s+)?warehouse\b', re.IGNORECASE),
    re.compile(r'\b(warehouse|bin[\s\-]?(number|no\.?)?|pickup\s+address)\b', re.IGNORECASE),
    re.compile(r'\bcan\s+i\s+(pick\s+up|collect|get)\b.{0,20}(today|part|warehouse)\b', re.IGNORECASE),
    re.compile(r'\b(reserve|order|request)\s+(a\s+)?(part|spare|item)\b', re.IGNORECASE),
    re.compile(r'\b(alternative|substitute)\s+(part|component)\b', re.IGNORECASE),
    re.compile(r'\b(inventory|stock)\s+(check|lookup|query|search|level)\b', re.IGNORECASE),

    # Component names WITH availability intent
    # (bare component names alone, e.g. "what is a bearing?" → RAG; stock queries → DB)
    re.compile(r'\b(seal[\s\-]?kit|impeller|coupling|contactor|contact[\s\-]?set|lubricant)\b.{0,50}(stock|available|warehouse|spare|part|reserve|pickup)\b', re.IGNORECASE),
    re.compile(r'\b(stock|available|warehouse|spare|part|reserve|pickup)\b.{0,50}(seal[\s\-]?kit|impeller|coupling|contactor|contact[\s\-]?set|lubricant)\b', re.IGNORECASE),
    re.compile(r'\b(bearing|gasket|belt|spring)\b.{0,50}(stock|available|warehouse|spare|part[\s\-]?(number|no)?|reserve|pickup|in\s*stock)\b', re.IGNORECASE),
    re.compile(r'\b(stock|available|warehouse|spare|part[\s\-]?(number|no)?|reserve|pickup|in\s*stock)\b.{0,50}(bearing|gasket|belt|spring)\b', re.IGNORECASE),

    # Materials for an active job
    re.compile(r'\bmaterials?\s+(for|required\s+for|needed\s+for)\s+(my\s+)?(job|wo|work[\s\-]?order|this)\b', re.IGNORECASE),
    re.compile(r'\bsf6\s+(cylinder|refill|bottle|tank)\b', re.IGNORECASE),   # SF6 stock (not SF6 theory)
]


# ── RAG override patterns ──────────────────────────────────────────────────────
# These fire ONLY on clear documentation/theory signals.
# They take priority over DB patterns when matched.
#
# NOT included here: generic words like "what is", "how does", "explain" —
# these appear in both DB and RAG queries and must NOT force RAG routing.

_RAG_OVERRIDE_PATTERNS: list[re.Pattern] = [

    # Standards and regulation codes — never appear in live DB queries
    re.compile(r'\b(IEC|IEEE|AS/NZS|OSHA|NFPA)\b'),
    re.compile(r'\b(standard|regulation|compliance|certification)\s+(number|code|document|reference|requirement)\b', re.IGNORECASE),

    # Explicit document artifact references
    re.compile(r'\b(manual|datasheet|schematic|wiring\s+diagram|single[\s\-]?line\s+diagram|SLD)\b', re.IGNORECASE),
    re.compile(r'\bshow\s+(me\s+)?(the\s+)?(diagram|drawing|schematic|wiring|layout|circuit|busbar)\b', re.IGNORECASE),

    # Arc flash — calculation/theory
    re.compile(r'\barc[\s\-]?flash\s+(calculation|boundary|energy|rating|label|study|incident)\b', re.IGNORECASE),

    # SF6 gas theory/properties (NOT cylinder stock — that is covered by DB pattern)
    re.compile(r'\bsf6\s+(gas|properties|pressure[\s\-]?rating|handling\s+procedure|decomposition|hazard)\b', re.IGNORECASE),

    # Refrigerant / cooling theory
    re.compile(r'\b(refrigerant|R[\-]?410A?|R[\-]?22)\b', re.IGNORECASE),
    re.compile(r'\bcooling\s+(capacity|theory|cycle|principle)\b', re.IGNORECASE),

    # MERV — always a document spec
    re.compile(r'\bmerv\b', re.IGNORECASE),

    # Physical constants/limits from manuals (NOT inventory specs)
    re.compile(r'\bminimum\s+safe\s+distance\b', re.IGNORECASE),
    re.compile(r'\btransformer\s+(capacity|rating|kva|mva)\b', re.IGNORECASE),
    re.compile(r'\b(noise|sound)\s+level\b', re.IGNORECASE),
    re.compile(r'\bdry\s+weight\b', re.IGNORECASE),
    re.compile(r'\b(max|maximum|rated|allowable)\s+(pressure|load|temperature)\b', re.IGNORECASE),
    re.compile(r'\bvibration\s+(rms|limit|spec)\b', re.IGNORECASE),
    re.compile(r'\btorque\s+(spec|value|limit|setting|for\s+(the\s+)?drain\s+plug)\b', re.IGNORECASE),
    re.compile(r'\b(acceptable|operating)\s+oil\s+pressure\b', re.IGNORECASE),
    re.compile(r'\boutlet\s+port\s+(size|spec|diameter)\b', re.IGNORECASE),
    re.compile(r'\bMCC\s+breaker\b', re.IGNORECASE),
    re.compile(r'\bairflow\s+capacity\b', re.IGNORECASE),

    # Safety rules from manuals (general, not WO-specific)
    re.compile(r'\b(five|5)\s+safety\s+rules\b', re.IGNORECASE),
    re.compile(r'\b(LOTO|lockout[\s/]?tagout)\s+(procedure|requirements?|standard|step)\b', re.IGNORECASE),

    # Training / theory
    re.compile(r'\b(training|certification)\s+(material|course|requirement|program)\b', re.IGNORECASE),
    re.compile(r'\bhow\s+does\s+.{1,30}work\b', re.IGNORECASE),
    re.compile(r'\btheory\s+of\b', re.IGNORECASE),
]


def _classify_via_regex(query: str) -> RouteType:
    """
    Rule-based fallback classifier.

    Logic:
      1. RAG override patterns checked first — clear documentation signals win.
      2. DB patterns checked — first match routes to DB_TOOL.
      3. Default to RAG (conservative: avoid spurious DB calls).
    """
    q = (query or "").strip()

    # Step 1 — RAG override (documentation-specific signals)
    for pat in _RAG_OVERRIDE_PATTERNS:
        if pat.search(q):
            logger.info(f"Regex → RAG (override: '{pat.pattern[:50]}')")
            return ROUTE_RAG

    # Step 2 — DB patterns
    for pat in _DB_PATTERNS:
        if pat.search(q):
            logger.info(f"Regex → DB_TOOL (matched: '{pat.pattern[:50]}')")
            return ROUTE_DB

    # Step 3 — Default to RAG
    logger.info("Regex → RAG (no DB patterns matched)")
    return ROUTE_RAG


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def classify_query(query: str) -> RouteType:
    """
    Classify a user query as DB_TOOL or RAG.

    Args:
        query: raw user query string (may include conversation context prefix)

    Returns:
        ROUTE_DB  ("DB_TOOL") — route to n8n tool-calling workflow
        ROUTE_RAG ("RAG")     — route to existing RAG pipeline
    """
    if not query or not query.strip():
        return ROUTE_RAG

    # Primary: LLM classifier
    llm_result = _classify_via_llm(query)
    if llm_result is not None:
        return llm_result

    # Fallback: regex classifier
    return _classify_via_regex(query)