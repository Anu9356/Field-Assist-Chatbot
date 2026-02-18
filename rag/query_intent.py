# rag/query_intent.py
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class IntentResult:
    intent: str
    reason: str


# High-level intents used to tune retrieval + answer building
INTENT_FACT = "FACT"
INTENT_COUNT_TOTAL = "COUNT_TOTAL"
INTENT_EQUIPMENT_ID = "EQUIPMENT_ID"
INTENT_PPE = "PPE"
INTENT_SAFETY_POLICY = "SAFETY_POLICY"
INTENT_STANDARDS = "STANDARDS"
INTENT_ENV_HAZARDS = "ENV_HAZARDS"
INTENT_PURPOSE_COMMISSION = "PURPOSE_COMMISSION"
INTENT_CLASSIFICATION_APPROVAL = "CLASSIFICATION_APPROVAL"


def detect_intent(query: str) -> IntentResult:
    """
    Lightweight, deterministic intent detection.
    No LLM dependency — safe for prod routing.

    Priority order (highest to lowest):
      1. Count / totals
      2. Equipment ID lookup
      3. PPE
      4. Standards / regulations
      5. Safety policy / procedures / training
      6. Environmental / chemical hazards
      7. Purpose / commissioning
      8. Classification / approval
      9. Default: FACT
    """
    q = (query or "").strip().lower()
    if not q:
        return IntentResult(INTENT_FACT, "empty query")

    # ── 1. Count / totals ────────────────────────────────────────────────────
    if any(k in q for k in (
        "how many", "total", "number of", "count",
        "installed in total", "in total",
    )):
        # avoid misclassifying equipment-id lookups
        if not re.search(r"\b(equipment\s*id|tag\s*id|asset\s*id|id\s*for)\b", q):
            return IntentResult(INTENT_COUNT_TOTAL, "count/total phrasing")

    # ── 2. Equipment ID lookup ───────────────────────────────────────────────
    if re.search(r"\b(equipment\s*id|tag\s*id|asset\s*id|id\s*for)\b", q):
        return IntentResult(INTENT_EQUIPMENT_ID, "equipment id lookup")

    # ── 3. PPE ───────────────────────────────────────────────────────────────
    if re.search(
        r"\b(ppe|personal protective equipment|protective equipment|"
        r"safety gear|protective gear|hard hat|helmet|gloves|goggles|"
        r"face shield|arc flash suit|safety boots|hi.?vis|high.?vis)\b",
        q,
    ):
        return IntentResult(INTENT_PPE, "ppe question")

    # ── 4. Standards / regulations ───────────────────────────────────────────
    if re.search(
        r"\b(osha|ieee|iec|nesc|nfpa|cfr|ansi|isa|regulation|regulations|"
        r"standard|standards|code|codes|compliance|certified|certification)\b",
        q,
    ):
        return IntentResult(INTENT_STANDARDS, "standards/regulations keywords")

    # ── 5. Safety policy / procedures / training ─────────────────────────────
    # Expanded to cover circuit breaker safety, SF6, lockout/tagout,
    # and general maintenance safety procedures
    if re.search(
        r"\b(safety|safe|precaution|precautions|procedure|procedures|"
        r"training|qualified|qualification|certification|"
        r"medical requirements|first aid|cpr|"
        r"confined space|fall protection|respirator|"
        r"sf6|sulphur hexafluoride|sulfur hexafluoride|"
        r"lockout|tagout|loto|isolation|isolate|"
        r"permit|work permit|hot work permit|"
        r"maintenance|servicing|service|inspect|inspection|"
        r"shutdown|de.?energi|energi)\b",
        q,
    ):
        return IntentResult(INTENT_SAFETY_POLICY, "safety/procedure keywords")

    # ── 6. Environmental / chemical hazards ──────────────────────────────────
    if re.search(
        r"\b(arc flash|arc blast|electrocution|energized|live.?line|"
        r"hot work|hazard|hazardous|toxic|chemical|gas leak|leak|"
        r"refrigerant|coolant|asphyxia|asphyxiation|"
        r"exposure|inhalation|ventilat)\b",
        q,
    ):
        return IntentResult(INTENT_ENV_HAZARDS, "hazards/environmental keywords")

    # ── 7. Purpose / commissioning ───────────────────────────────────────────
    if re.search(
        r"\b(purpose|commissioned|commissioning|serves|step.?down|"
        r"function|used for|what does|what is the role)\b",
        q,
    ):
        return IntentResult(INTENT_PURPOSE_COMMISSION, "purpose/commission keywords")

    # ── 8. Classification / approval ─────────────────────────────────────────
    if re.search(
        r"\b(classification|internal use|approved by|prepared by|revision date|"
        r"document class|document type|version)\b",
        q,
    ):
        return IntentResult(INTENT_CLASSIFICATION_APPROVAL, "classification/approval keywords")

    # ── 9. Default ───────────────────────────────────────────────────────────
    return IntentResult(INTENT_FACT, "default factual")