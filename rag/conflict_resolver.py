"""
conflict_resolver.py  —  rag/conflict_resolver.py
Ranks conflicting documents and provides resolution recommendations.
Implements CL AC 3: authority level, recency, doc type hierarchy.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from .conflict_detector import Conflict, ConflictSeverity, DocumentChunk

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────
# Document type authority hierarchy  (higher = more authoritative)
# Customise this for your domain.
# ─────────────────────────────────────────────────────────────────────

DOC_TYPE_RANK: dict[str, int] = {
    "regulation":     100,
    "standard":        90,
    "oem_manual":      80,
    "safety_bulletin": 75,
    "technical_spec":  70,
    "service_manual":  60,
    "field_guide":     50,
    "training_doc":    40,
    "unknown":         10,
}


@dataclass
class ResolutionSuggestion:
    preferred_doc_id:      str
    preferred_source:      str
    reason:                str
    confidence:            str        # "high" | "medium" | "low"
    caveats:               list[str]
    recommended_action:    str
    authority_score_a:     int
    authority_score_b:     int


class ConflictResolver:
    """
    For each Conflict, decides which document is more authoritative
    and returns a structured ResolutionSuggestion.
    """

    def resolve(self, conflicts: list[Conflict]) -> list[dict]:
        """
        Returns a list of resolution payloads (JSON-serialisable dicts),
        one per conflict, in the same order as the input list.
        """
        return [self._resolve_one(c) for c in conflicts]

    # ─────────────────────────────────────────────────────────────────

    def _resolve_one(self, conflict: Conflict) -> dict:
        a, b   = conflict.chunk_a, conflict.chunk_b
        score_a = self._authority_score(a)
        score_b = self._authority_score(b)

        if score_a != score_b:
            preferred    = a if score_a > score_b else b
            reason_parts = self._build_reason(a, b, score_a, score_b)
            confidence   = "high" if abs(score_a - score_b) >= 20 else "medium"
        else:
            # tie-break by recency
            preferred, reason_parts = self._tiebreak_by_date(a, b)
            confidence = "medium"

        caveats           = self._build_caveats(conflict, preferred, a, b)
        recommended_action = self._recommend_action(conflict.severity, preferred, a, b)

        suggestion = ResolutionSuggestion(
            preferred_doc_id   = preferred.doc_id,
            preferred_source   = preferred.source,
            reason             = " ".join(reason_parts),
            confidence         = confidence,
            caveats            = caveats,
            recommended_action = recommended_action,
            authority_score_a  = score_a,
            authority_score_b  = score_b,
        )

        return {
            "conflict_type":       conflict.conflict_type.value,
            "severity":            conflict.severity.value,
            "resolution": {
                "preferred_doc_id":   suggestion.preferred_doc_id,
                "preferred_source":   suggestion.preferred_source,
                "reason":             suggestion.reason,
                "confidence":         suggestion.confidence,
                "authority_score": {
                    a.source: suggestion.authority_score_a,
                    b.source: suggestion.authority_score_b,
                },
                "caveats":            suggestion.caveats,
                "recommended_action": suggestion.recommended_action,
            },
        }

    # ─────────────────────────────────────────────────────────────────
    # Scoring helpers
    # ─────────────────────────────────────────────────────────────────

    def _authority_score(self, chunk: DocumentChunk) -> int:
        """
        Composite score = doc_type_rank + explicit authority field.
        Explicit authority (set at ingestion time) can override type ranking.
        """
        type_rank  = DOC_TYPE_RANK.get(chunk.doc_type.lower(), 10)
        return type_rank + (chunk.authority * 10)

    def _build_reason(
        self,
        a: DocumentChunk,
        b: DocumentChunk,
        score_a: int,
        score_b: int,
    ) -> list[str]:
        """Explain why one document is preferred over the other."""
        preferred  = a if score_a > score_b else b
        other      = b if score_a > score_b else a
        parts = [
            f"'{preferred.source}' is preferred over '{other.source}'.",
            f"Document type '{preferred.doc_type}' ranks higher than '{other.doc_type}'",
            f"(authority scores: {preferred.source}={max(score_a,score_b)}, "
            f"{other.source}={min(score_a,score_b)}).",
        ]
        return parts

    def _tiebreak_by_date(
        self,
        a: DocumentChunk,
        b: DocumentChunk,
    ) -> tuple[DocumentChunk, list[str]]:
        """Break ties using document dates when available."""
        date_a = self._parse_date(a.date)
        date_b = self._parse_date(b.date)

        if date_a and date_b:
            if date_a >= date_b:
                return a, [
                    f"Equal authority scores; '{a.source}' is more recent ({a.date}).",
                ]
            else:
                return b, [
                    f"Equal authority scores; '{b.source}' is more recent ({b.date}).",
                ]
        elif date_a:
            return a, [f"Only '{a.source}' has a known date; preferred by recency."]
        elif date_b:
            return b, [f"Only '{b.source}' has a known date; preferred by recency."]
        else:
            return a, ["Could not determine recency; defaulting to first document."]

    @staticmethod
    def _parse_date(date_str: Optional[str]) -> Optional[datetime]:
        """Parse a date string in common formats."""
        if not date_str:
            return None
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y"):
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                pass
        return None

    # ─────────────────────────────────────────────────────────────────
    # Caveats & action
    # ─────────────────────────────────────────────────────────────────

    def _build_caveats(
        self,
        conflict: Conflict,
        preferred: DocumentChunk,
        a: DocumentChunk,
        b: DocumentChunk,
    ) -> list[str]:
        """Generate caveats to accompany a resolution recommendation."""
        caveats = []
        other = b if preferred.doc_id == a.doc_id else a

        if conflict.severity == ConflictSeverity.CRITICAL:
            caveats.append(
                "⚠️ Safety-critical conflict — consult a qualified engineer "
                "before acting on either document."
            )

        if not preferred.date:
            caveats.append(
                f"'{preferred.source}' has no version date; "
                "verify it is the current revision."
            )

        if other.authority >= DOC_TYPE_RANK.get(preferred.doc_type.lower(), 10):
            caveats.append(
                f"'{other.source}' has a comparable authority rating; "
                "manual review is recommended."
            )

        if not caveats:
            caveats.append("No additional caveats — preference is clear.")

        return caveats

    def _recommend_action(
        self,
        severity: ConflictSeverity,
        preferred: DocumentChunk,
        a: DocumentChunk,
        b: DocumentChunk,
    ) -> str:
        """Return recommended action text based on severity and preferred source."""
        other = (b if preferred.doc_id == a.doc_id else a)
        if severity == ConflictSeverity.CRITICAL:
            return (
                f"STOP — escalate to engineering team. "
                f"Preferred source: '{preferred.source}'. "
                f"Do NOT rely on '{other.source}' until conflict is resolved."
            )
        elif severity == ConflictSeverity.HIGH:
            return (
                f"Use values from '{preferred.source}'. "
                f"Raise a document review request for '{other.source}'."
            )
        elif severity == ConflictSeverity.MEDIUM:
            return (
                f"Follow '{preferred.source}' as primary guidance. "
                f"Note discrepancy in work order for later review."
            )
        else:
            return f"Prefer '{preferred.source}'; discrepancy is minor."
