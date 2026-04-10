# rag/query_intent.py
import re
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass(frozen=True)
class IntentResult:
    intent: str
    reason: str


@dataclass
class VisualEntityResult:
    """ST-4.1.2 – extracted entities for visual/diagram queries."""
    equipment_ids: List[str] = field(default_factory=list)
    diagram_types: List[str] = field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: Optional[str] = None


@dataclass
class ComparisonEntityResult:
    """Entities for comparison queries."""
    equipment_ids: List[str] = field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: Optional[str] = None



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
INTENT_MAINTENANCE_STATUS = "MAINTENANCE_STATUS"
# ST-4.1.1 – Visual content / diagram / schematic queries
INTENT_VISUAL = "VISUAL"
INTENT_PROCEDURE = "PROCEDURE"
INTENT_COMPARISON = "COMPARISON"


# ──────────────────────────────────────────────────────────────
# ST-4.1.1  Visual-intent keyword patterns
# ──────────────────────────────────────────────────────────────
_VISUAL_INTENT_RE = re.compile(
    r"\b("
    r"diagram|schematic|schematics|wiring diagram|wiring|"
    r"hydraulic diagram|hydraulic|installation diagram|installation drawing|"
    r"mounting|mounting bracket|parts breakdown|parts diagram|"
    r"exploded view|exploded|assembly drawing|assembly diagram|"
    r"piping diagram|piping|p&id|electrical diagram|electrical drawing|"
    r"circuit diagram|circuit|layout diagram|layout drawing|"
    r"flow diagram|flow chart|block diagram|"
    r"show me|display|view|visual|picture|image|figure|drawing|illustration|"
    r"page with|pages with|section with diagrams|section with schematics"
    r")\b",
    re.IGNORECASE,
)

# ──────────────────────────────────────────────────────────────
# ST-4.1.2  Equipment ID / model extraction patterns
# ──────────────────────────────────────────────────────────────
_EQUIPMENT_ID_RE = re.compile(
    r"\b("
    r"[A-Z]{1,4}-\d{1,6}[A-Z]?"              # TSC-89, PS-4, EQ-001, HP-12
    r"|AC-\d{3,6}X"                            # AC-5000X
    r"|[A-Z]{2,5}\d{2,6}"                      # HP12, PS456
    r"|S-\d{1,4}"                              # S-456
    r")\b",
    re.IGNORECASE,
)

# ──────────────────────────────────────────────────────────────
# ST-4.1.2  Diagram-type keyword mapping
# ──────────────────────────────────────────────────────────────
_DIAGRAM_TYPE_KEYWORDS: List[tuple] = [
    ("wiring",       re.compile(r"\b(wiring|electrical|circuit)\b", re.IGNORECASE)),
    ("hydraulic",    re.compile(r"\b(hydraulic|fluid|oil circuit)\b", re.IGNORECASE)),
    ("installation", re.compile(r"\b(installation|install|mounting bracket|mount)\b", re.IGNORECASE)),
    ("piping",       re.compile(r"\b(piping|p&id|pipe)\b", re.IGNORECASE)),
    ("parts",        re.compile(r"\b(parts|parts breakdown|exploded|assembly|spare parts)\b", re.IGNORECASE)),
    ("layout",       re.compile(r"\b(layout|floor plan|site plan|arrangement)\b", re.IGNORECASE)),
    ("flow",         re.compile(r"\b(flow diagram|flow chart|block diagram|process flow)\b", re.IGNORECASE)),
    ("general",      re.compile(r"\b(diagram|schematic|drawing|figure|illustration|visual)\b", re.IGNORECASE)),
]


def extract_visual_entities(query: str) -> VisualEntityResult:
    """
    ST-4.1.2 – Extract equipment IDs and diagram type from a visual query.
    Returns a VisualEntityResult with extracted entities and a clarification
    question when the query is ambiguous.
    """
    q = (query or "").strip()

    equipment_ids = list(dict.fromkeys(
        m.upper() for m in _EQUIPMENT_ID_RE.findall(q)
    ))

    diagram_types: List[str] = []
    for dtype, pattern in _DIAGRAM_TYPE_KEYWORDS:
        if pattern.search(q):
            diagram_types.append(dtype)

    # Deduplicate while preserving order; "general" only if nothing else
    unique_types: List[str] = list(dict.fromkeys(diagram_types))
    if len(unique_types) > 1 and "general" in unique_types:
        unique_types.remove("general")
    if not unique_types:
        unique_types = ["general"]

    # Clarification needed if no equipment ID found in a visual query
    needs_clarification = False
    clarification_question: Optional[str] = None
    if not equipment_ids:
        needs_clarification = True
        dtype_hint = unique_types[0] if unique_types else "diagram"
        clarification_question = (
            f"Could you specify the equipment ID or model number for the {dtype_hint} "
            f"you're looking for? (e.g. TSC-89, PS-4, AC-5000X)"
        )

    return VisualEntityResult(
        equipment_ids=equipment_ids,
        diagram_types=unique_types,
        needs_clarification=needs_clarification,
        clarification_question=clarification_question,
    )

def extract_comparison_entities(query: str) -> ComparisonEntityResult:
    """
    Extracts two equipment IDs for a comparison query. Prompts for clarification if < 2 are found.
    """
    q = (query or "").strip()
    equipment_ids = list(dict.fromkeys(
        m.upper() for m in _EQUIPMENT_ID_RE.findall(q)
    ))
    
    needs_clarification = False
    clarification_question = None
    if len(equipment_ids) < 2:
        needs_clarification = True
        if len(equipment_ids) == 1:
            clarification_question = f"You mentioned {equipment_ids[0]}. What other equipment model would you like to compare it with?"
        else:
            clarification_question = "Which two equipment models would you like to compare? (e.g. AC-5000X vs P-147)"
            
    return ComparisonEntityResult(
        equipment_ids=equipment_ids[:2],
        needs_clarification=needs_clarification,
        clarification_question=clarification_question
    )




def detect_intent(query: str) -> IntentResult:
    """
    Priority order:
      1. Visual / diagram / schematic           ← NEW (EPIC-04 ST-4.1.1)
      2. Count / totals
      3. Equipment ID lookup
      4. Maintenance status / register / work-order / inspection
      5. PPE
      6. Standards / regulations
      7. Safety policy / procedures / training
      8. Environmental / chemical hazards
      9. Purpose / commissioning
      10. Classification / approval
      11. Default: FACT
    """
    q = (query or "").strip().lower()
    if not q:
        return IntentResult(INTENT_FACT, "empty query")

    # 1. Visual / diagram (NEW – ST-4.1.1)
    if _VISUAL_INTENT_RE.search(query):  # use original case for regex
        return IntentResult(INTENT_VISUAL, "visual/diagram/schematic keywords")

    # 1b. Comparison
    if re.search(r"\b(compare|vs|versus|differences? between|compatible with|compatibility|same as)\b", q):
        return IntentResult(INTENT_COMPARISON, "comparison phrasing detected")


    # 2. Count / totals
    if any(k in q for k in ("how many", "total", "number of", "count", "installed in total", "in total")):
        if not re.search(r"\b(equipment\s*id|tag\s*id|asset\s*id|id\s*for)\b", q):
            return IntentResult(INTENT_COUNT_TOTAL, "count/total phrasing")

    # 3. Equipment ID lookup
    if re.search(r"\b(equipment\s*id|tag\s*id|asset\s*id|id\s*for)\b", q):
        return IntentResult(INTENT_EQUIPMENT_ID, "equipment id lookup")

    # 4. Maintenance status / register / work-order / inspection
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

    # 5. PPE
    if re.search(
        r"\b(ppe|personal protective equipment|protective equipment|"
        r"safety gear|protective gear|hard hat|helmet|gloves|goggles|"
        r"face shield|arc flash suit|safety boots|hi.?vis|high.?vis)\b", q):
        return IntentResult(INTENT_PPE, "ppe question")

    # 6. Standards / regulations
    if re.search(
        r"\b(osha|ieee|iec|nesc|nfpa|cfr|ansi|isa|regulation|regulations|"
        r"standard|standards|code|codes|compliance|certified|certification)\b", q):
        return IntentResult(INTENT_STANDARDS, "standards/regulations keywords")

    # 7. Safety policy / procedures / training
    if re.search(
        r"\b(safety|safe|precaution|precautions|procedure|procedures|"
        r"training|qualified|qualification|certification|"
        r"medical requirements|first aid|cpr|confined space|fall protection|"
        r"respirator|sf6|sulphur hexafluoride|sulfur hexafluoride|"
        r"lockout|tagout|loto|isolation|isolate|permit|work permit|hot work permit|"
        r"maintenance|servicing|service|shutdown|de.?energi|energi)\b", q):
        return IntentResult(INTENT_SAFETY_POLICY, "safety/procedure keywords")

    # 8. Environmental / chemical hazards
    if re.search(
        r"\b(arc flash|arc blast|electrocution|energized|live.?line|"
        r"hot work|hazard|hazardous|toxic|chemical|gas leak|leak|"
        r"refrigerant|coolant|asphyxia|asphyxiation|exposure|inhalation|ventilat)\b", q):
        return IntentResult(INTENT_ENV_HAZARDS, "hazards/environmental keywords")

    # 9. Purpose / commissioning
    if re.search(
        r"\b(purpose|commissioned|commissioning|serves|step.?down|"
        r"function|used for|what does|what is the role)\b", q):
        return IntentResult(INTENT_PURPOSE_COMMISSION, "purpose/commission keywords")

    # 10. Classification / approval
    if re.search(
        r"\b(classification|internal use|approved by|prepared by|revision date|"
        r"document class|document type|version)\b", q):
        return IntentResult(INTENT_CLASSIFICATION_APPROVAL, "classification/approval keywords")
    
    procedure_keywords = [
        "procedure", "steps", "how to", "process", "instructions",
        "sequence", "checklist", "start up", "shut down", "loto",
        "lock out", "tag out", "install", "commission", "replace",
        "remove", "disassemble", "assemble", "troubleshoot", "calibrate",
    ]

    if any(kw in q for kw in procedure_keywords):
        return IntentResult(intent=INTENT_PROCEDURE, reason="Procedure/steps keyword matched")
    

    # 11. Default
    return IntentResult(INTENT_FACT, "default factual")