"""
conflict_presenter.py  —  rag/conflict_presenter.py
Formats detected conflicts into structured API-ready dicts
with side-by-side comparison, metadata, and visual warning levels.
"""

from dataclasses import asdict
from typing import Any
from .conflict_detector import Conflict, ConflictSeverity


# ── Visual warning config (used by the frontend) ──────────────────────

_SEVERITY_STYLE: dict[ConflictSeverity, dict] = {
    ConflictSeverity.CRITICAL: {
        "color":   "#FF3B30",
        "icon":    "🚨",
        "label":   "CRITICAL",
        "banner":  "Immediate attention required — safety-critical conflict",
    },
    ConflictSeverity.HIGH: {
        "color":   "#FF9500",
        "icon":    "⚠️",
        "label":   "HIGH",
        "banner":  "High-priority conflict — verify before proceeding",
    },
    ConflictSeverity.MEDIUM: {
        "color":   "#FFCC00",
        "icon":    "ℹ️",
        "label":   "MEDIUM",
        "banner":  "Potential conflict — review recommended",
    },
    ConflictSeverity.LOW: {
        "color":   "#34C759",
        "icon":    "📝",
        "label":   "LOW",
        "banner":  "Minor discrepancy — informational only",
    },
}


def _chunk_meta(chunk) -> dict[str, Any]:
    """Serialize document metadata for display."""
    return {
        "doc_id":    chunk.doc_id,
        "source":    chunk.source,
        "version":   chunk.version or "N/A",
        "date":      chunk.date or "N/A",
        "doc_type":  chunk.doc_type,
        "authority": chunk.authority,
        "page":      chunk.page,
    }


class ConflictPresenter:
    """
    Turns raw Conflict objects into JSON-serializable dicts
    ready to be returned from a FastAPI endpoint.
    """

    def present(self, conflicts: list[Conflict]) -> dict[str, Any]:
        """
        Top-level presentation payload.

        Returns
        -------
        {
          "total": int,
          "summary": { severity_level: count },
          "has_critical": bool,
          "conflicts": [ <conflict_card>, … ]
        }
        """
        cards  = [self._make_card(c) for c in conflicts]
        counts = {s.value: 0 for s in ConflictSeverity}
        for c in conflicts:
            counts[c.severity.value] += 1

        return {
            "total":        len(conflicts),
            "summary":      counts,
            "has_critical": counts[ConflictSeverity.CRITICAL.value] > 0,
            "conflicts":    cards,
        }

    def _make_card(self, conflict: Conflict) -> dict[str, Any]:
        """
        Build one conflict card suitable for side-by-side UI rendering.
        """
        style = _SEVERITY_STYLE[conflict.severity]

        return {
            # ── identity ───────────────────────────────────
            "type":        conflict.conflict_type.value,
            "severity":    conflict.severity.value,
            "description": conflict.description,
            "context":     conflict.context,
            "tags":        conflict.tags,

            # ── visual hints for the frontend ──────────────
            "visual": {
                "color":  style["color"],
                "icon":   style["icon"],
                "label":  style["label"],
                "banner": style["banner"],
            },

            # ── side-by-side comparison ────────────────────
            "comparison": {
                "document_a": {
                    "metadata": _chunk_meta(conflict.chunk_a),
                    "snippet":  conflict.snippet_a,
                },
                "document_b": {
                    "metadata": _chunk_meta(conflict.chunk_b),
                    "snippet":  conflict.snippet_b,
                },
            },
        }

    def present_for_llm(self, conflicts: list[Conflict]) -> str:
        """
        Compact text block to inject into an LLM prompt
        so the RAG answer can mention conflicts automatically.
        """
        if not conflicts:
            return ""

        lines = [
            f"\n⚠️  {len(conflicts)} conflict(s) detected across retrieved documents:\n"
        ]
        for i, c in enumerate(conflicts, 1):
            style = _SEVERITY_STYLE[c.severity]
            lines.append(
                f"{i}. [{style['label']}] {c.conflict_type.value.upper()} — "
                f"{c.description}\n"
                f"   Doc A: {c.chunk_a.source}  |  Doc B: {c.chunk_b.source}\n"
            )
        lines.append(
            "Please acknowledge these conflicts in your answer "
            "and advise the user to consult the authoritative source.\n"
        )
        return "\n".join(lines)