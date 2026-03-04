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
# Tabular / register / maintenance-log queries (xlsx sources)
# These get gap_override=100 and max_per_document=30 so all xlsx sheet chunks
# are retrieved — not just Equipment Inventory rows.
INTENT_MAINTENANCE_STATUS = "MAINTENANCE_STATUS"


def detect_intent(query: str) -> IntentResult:
    """
    Priority order:
      1. Count / totals
      2. Equipment ID lookup
      3. Maintenance status / register / work-order / inspection  ← NEW (xlsx tabular)
      4. PPE
      5. Standards / regulations
      6. Safety policy / procedures / training
      7. Environmental / chemical hazards
      8. Purpose / commissioning
      9. Classification / approval
      10. Default: FACT
    """
    q = (query or "").strip().lower()
    if not q:
        return IntentResult(INTENT_FACT, "empty query")

    # 1. Count / totals
    if any(k in q for k in ("how many","total","number of","count","installed in total","in total")):
        if not re.search(r"\b(equipment\s*id|tag\s*id|asset\s*id|id\s*for)\b", q):
            return IntentResult(INTENT_COUNT_TOTAL, "count/total phrasing")

    # 2. Equipment ID lookup
    if re.search(r"\b(equipment\s*id|tag\s*id|asset\s*id|id\s*for)\b", q):
        return IntentResult(INTENT_EQUIPMENT_ID, "equipment id lookup")

    # 3. Maintenance status / register / work-order / inspection
    # Must come BEFORE SAFETY_POLICY — "inspection", "maintenance", "service" would
    # otherwise match SAFETY_POLICY and lose the gap_override=100 needed for xlsx.
    if re.search(
        r"\b(overdue|work order|wo-\d+|maintenance log|technician|who performed|"
        r"inspection|checklist|check item|passed|failed|warn|warning|"
        r"spare part|spare parts|reorder|stock level|storeroom|stored|"
        r"discharge pressure|measured|result|site [a-c]|which equipment|"
        r"issue found|action taken|last inspection|next due|status of)\b",
        q,
    ):
        return IntentResult(INTENT_MAINTENANCE_STATUS,
                            "maintenance status/schedule/overdue/inspection/register keywords")

    # 4. PPE
    if re.search(
        r"\b(ppe|personal protective equipment|protective equipment|"
        r"safety gear|protective gear|hard hat|helmet|gloves|goggles|"
        r"face shield|arc flash suit|safety boots|hi.?vis|high.?vis)\b", q):
        return IntentResult(INTENT_PPE, "ppe question")

    # 5. Standards / regulations
    if re.search(
        r"\b(osha|ieee|iec|nesc|nfpa|cfr|ansi|isa|regulation|regulations|"
        r"standard|standards|code|codes|compliance|certified|certification)\b", q):
        return IntentResult(INTENT_STANDARDS, "standards/regulations keywords")

    # 6. Safety policy / procedures / training
    if re.search(
        r"\b(safety|safe|precaution|precautions|procedure|procedures|"
        r"training|qualified|qualification|certification|"
        r"medical requirements|first aid|cpr|confined space|fall protection|"
        r"respirator|sf6|sulphur hexafluoride|sulfur hexafluoride|"
        r"lockout|tagout|loto|isolation|isolate|permit|work permit|hot work permit|"
        r"maintenance|servicing|service|shutdown|de.?energi|energi)\b", q):
        return IntentResult(INTENT_SAFETY_POLICY, "safety/procedure keywords")

    # 7. Environmental / chemical hazards
    if re.search(
        r"\b(arc flash|arc blast|electrocution|energized|live.?line|"
        r"hot work|hazard|hazardous|toxic|chemical|gas leak|leak|"
        r"refrigerant|coolant|asphyxia|asphyxiation|exposure|inhalation|ventilat)\b", q):
        return IntentResult(INTENT_ENV_HAZARDS, "hazards/environmental keywords")

    # 8. Purpose / commissioning
    if re.search(
        r"\b(purpose|commissioned|commissioning|serves|step.?down|"
        r"function|used for|what does|what is the role)\b", q):
        return IntentResult(INTENT_PURPOSE_COMMISSION, "purpose/commission keywords")

    # 9. Classification / approval
    if re.search(
        r"\b(classification|internal use|approved by|prepared by|revision date|"
        r"document class|document type|version)\b", q):
        return IntentResult(INTENT_CLASSIFICATION_APPROVAL, "classification/approval keywords")

    # 10. Default
    return IntentResult(INTENT_FACT, "default factual")