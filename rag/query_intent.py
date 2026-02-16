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
    No LLM dependency → safe for prod routing.
    """
    q = (query or "").strip().lower()
    if not q:
        return IntentResult(INTENT_FACT, "empty query")

    # Count / totals
    if any(
        k in q
        for k in (
            "how many",
            "total",
            "number of",
            "count",
            "installed in total",
            "in total",
        )
    ):
        # avoid misclassifying equipment-id lookups
        if not re.search(r"\b(equipment\s*id|tag\s*id|asset\s*id|id\s*for)\b", q):
            return IntentResult(INTENT_COUNT_TOTAL, "count/total phrasing")

    # Equipment ID lookup
    if re.search(r"\b(equipment\s*id|tag\s*id|asset\s*id|id\s*for)\b", q):
        return IntentResult(INTENT_EQUIPMENT_ID, "equipment id lookup")

    # PPE
    if re.search(r"\b(ppe|personal protective equipment|protective equipment)\b", q):
        return IntentResult(INTENT_PPE, "ppe question")

    # Standards / regulations
    if re.search(r"\b(osha|ieee|iec|nesc|cfr|regulation|standard|standards|code)\b", q):
        return IntentResult(INTENT_STANDARDS, "standards/regulations keywords")

    # Safety policy / training / certification
    if re.search(
        r"\b(certification|training|qualified|qualification|medical requirements|first aid|cpr|confined space|fall protection|respirator|sf6)\b",
        q,
    ):
        return IntentResult(INTENT_SAFETY_POLICY, "safety/training keywords")

    # Environmental hazards
    if re.search(
        r"\b(arc flash|arc blast|electrocution|energized|live-line|hot work|hazard)\b",
        q,
    ):
        return IntentResult(INTENT_ENV_HAZARDS, "hazards keywords")

    # Purpose / commissioning
    if re.search(r"\b(purpose|commissioned|commissioning|serves|step down)\b", q):
        return IntentResult(INTENT_PURPOSE_COMMISSION, "purpose/commission keywords")

    # Classification / approval
    if re.search(
        r"\b(classification|internal use|approved by|prepared by|revision date)\b", q
    ):
        return IntentResult(
            INTENT_CLASSIFICATION_APPROVAL, "classification/approval keywords"
        )

    return IntentResult(INTENT_FACT, "default factual")
