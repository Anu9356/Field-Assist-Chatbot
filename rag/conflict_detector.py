"""
conflict_detector.py  —  rag/conflict_detector.py
Detects semantic, numerical, procedural and safety conflicts
across documents retrieved by the existing RAG pipeline.
"""

import re
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# Data shapes
# ─────────────────────────────────────────────

class ConflictType(str, Enum):
    NUMERICAL      = "numerical"
    PROCEDURAL     = "procedural"
    SAFETY         = "safety"
    SEMANTIC       = "semantic"


class ConflictSeverity(str, Enum):
    CRITICAL = "critical"   # safety / hard contradictions
    HIGH     = "high"       # numerical / procedural
    MEDIUM   = "medium"     # semantic divergence
    LOW      = "low"        # minor wording differences


@dataclass
class DocumentChunk:
    """Wraps a retrieved chunk + its metadata."""
    content:       str
    doc_id:        str
    source:        str                        # filename / URL
    version:       Optional[str]  = None
    date:          Optional[str]  = None
    authority:     int            = 0         # higher = more authoritative
    doc_type:      str            = "unknown" # standard / manual / regulation …
    page:          Optional[int]  = None


@dataclass
class Conflict:
    conflict_type:  ConflictType
    severity:       ConflictSeverity
    description:    str
    chunk_a:        DocumentChunk
    chunk_b:        DocumentChunk
    snippet_a:      str                       # short relevant excerpt
    snippet_b:      str
    context:        str = ""                  # extra detail / what triggered it
    tags:           list[str] = field(default_factory=list)


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

# Common unit families — values in the same family are comparable
_UNIT_FAMILIES = {
    "pressure":    ["psi", "bar", "mpa", "kpa", "pa"],
    "temperature": ["°c", "°f", "celsius", "fahrenheit", "kelvin", "k"],
    "torque":      ["nm", "ft-lb", "ft·lb", "in-lb", "in·lb"],
    "flow":        ["gpm", "lpm", "l/min", "gal/min"],
    "voltage":     ["v", "kv", "mv"],
    "current":     ["a", "ma", "amp"],
}

# Words that signal a procedure / ordered step
_PROCEDURE_KEYWORDS = [
    "step", "first", "then", "next", "finally", "before", "after",
    "must", "shall", "should", "do not", "never", "always",
    "procedure", "sequence", "order",
]

# Safety-critical phrases
_SAFETY_KEYWORDS = [
    "warning", "caution", "danger", "hazard", "safety", "ppe",
    "lockout", "tagout", "emergency", "critical", "fatal",
    "explosive", "flammable", "toxic", "pressure relief",
]

# Thresholds
_NUMERICAL_TOLERANCE   = 0.05   # 5 % relative difference → flag
_SEMANTIC_SIMILARITY_THRESHOLD = 0.75  # cosine similarity below this → possible conflict


def _extract_numbers(text: str) -> list[tuple[float, str, str]]:
    """
    Returns list of (value, unit, full_match) tuples from text.
    E.g. "pressure 150 psi" → [(150.0, 'psi', '150 psi')]
    """
    pattern = re.compile(
        r"(\d[\d,]*\.?\d*)\s*"                          # number
        r"(psi|bar|mpa|kpa|°c|°f|nm|ft-lb|gpm|lpm"
        r"|kv?|mv?|amp|ma|rpm|mm|cm|m\b|kg|lb|%|°)",
        re.IGNORECASE,
    )
    results = []
    for m in pattern.finditer(text):
        raw_val = m.group(1).replace(",", "")
        try:
            results.append((float(raw_val), m.group(2).lower(), m.group(0)))
        except ValueError:
            pass
    return results


def _unit_family(unit: str) -> Optional[str]:
    """Map a unit to its broader family (e.g., pressure, flow)."""
    u = unit.lower()
    for family, members in _UNIT_FAMILIES.items():
        if u in members:
            return family
    return None


def _has_keywords(text: str, keywords: list[str]) -> bool:
    """Return True if any keyword appears in text."""
    t = text.lower()
    return any(kw in t for kw in keywords)


def _short_snippet(text: str, max_chars: int = 200) -> str:
    """Return a truncated text snippet with ellipsis."""
    text = text.strip()
    return text[:max_chars] + ("…" if len(text) > max_chars else "")


# ─────────────────────────────────────────────
# Core detector
# ─────────────────────────────────────────────

class ConflictDetector:
    """
    Compare pairs of DocumentChunks and return detected Conflict objects.

    Usage
    -----
    detector = ConflictDetector()
    conflicts = detector.detect(chunks)          # list[DocumentChunk]
    """

    def __init__(self, numerical_tolerance: float = _NUMERICAL_TOLERANCE):
        self.numerical_tolerance = numerical_tolerance

    # ── public entry point ──────────────────────────────────────────────

    def detect(self, chunks: list[DocumentChunk]) -> list[Conflict]:
        """
        Run all detectors over every pair of chunks from different documents.
        Returns de-duplicated list of Conflict objects sorted by severity.
        """
        conflicts: list[Conflict] = []

        pairs = [
            (chunks[i], chunks[j])
            for i in range(len(chunks))
            for j in range(i + 1, len(chunks))
            if chunks[i].doc_id != chunks[j].doc_id
        ]

        for a, b in pairs:
            conflicts += self._check_numerical(a, b)
            conflicts += self._check_safety(a, b)
            conflicts += self._check_procedural(a, b)
            conflicts += self._check_semantic(a, b)

        # ── DEDUPLICATION ──────────────────────────────────────────────
        # Key: (conflict_type, doc_id_a, doc_id_b, description)
        # Normalise doc pair so (A,B) and (B,A) are treated as the same conflict
        seen: set[tuple] = set()
        unique_conflicts: list[Conflict] = []
        for c in conflicts:
            pair = tuple(sorted([c.chunk_a.doc_id, c.chunk_b.doc_id]))
            key  = (c.conflict_type, pair, c.description)
            if key not in seen:
                seen.add(key)
                unique_conflicts.append(c)

        # sort: critical → high → medium → low
        _order = {s: i for i, s in enumerate(ConflictSeverity)}
        unique_conflicts.sort(key=lambda c: _order[c.severity])

        logger.info("ConflictDetector found %d conflict(s) across %d chunks",
                    len(unique_conflicts), len(chunks))
        return unique_conflicts
    # ── numerical contradiction ─────────────────────────────────────────

    def _check_numerical(self, a: DocumentChunk, b: DocumentChunk) -> list[Conflict]:
        nums_a = _extract_numbers(a.content)
        nums_b = _extract_numbers(b.content)
        conflicts = []

        for val_a, unit_a, match_a in nums_a:
            for val_b, unit_b, match_b in nums_b:
                if _unit_family(unit_a) != _unit_family(unit_b):
                    continue
                if unit_a != unit_b:
                    continue
                if val_a == 0 and val_b == 0:
                    continue

                denom    = max(abs(val_a), abs(val_b))
                rel_diff = abs(val_a - val_b) / denom

                if rel_diff <= self.numerical_tolerance:
                    continue

                # ── FALSE POSITIVE GUARD ──────────────────────────────
                # If BOTH values appear together in chunk_a OR chunk_b,
                # they are complementary specs (e.g. 500kV/132kV substation),
                # NOT a contradiction between documents.
                vals_in_a = {v for v, u, _ in nums_a if u == unit_a}
                vals_in_b = {v for v, u, _ in nums_b if u == unit_b}

                if val_a in vals_in_b and val_b in vals_in_b:
                    # both values exist together in chunk_b → not a conflict
                    continue
                if val_a in vals_in_a and val_b in vals_in_a:
                    # both values exist together in chunk_a → not a conflict
                    continue
                # ─────────────────────────────────────────────────────

                severity = ConflictSeverity.CRITICAL if _has_keywords(
                    a.content + b.content, _SAFETY_KEYWORDS
                ) else ConflictSeverity.HIGH

                conflicts.append(Conflict(
                    conflict_type = ConflictType.NUMERICAL,
                    severity      = severity,
                    description   = (
                        f"Numerical contradiction: '{match_a}' vs '{match_b}' "
                        f"({rel_diff*100:.1f}% difference)"
                    ),
                    chunk_a   = a,
                    chunk_b   = b,
                    snippet_a = _short_snippet(a.content),
                    snippet_b = _short_snippet(b.content),
                    context   = f"Unit: {unit_a}, Values: {val_a} vs {val_b}",
                    tags      = ["numerical", _unit_family(unit_a) or unit_a],
                ))
        return conflicts
    # ── safety requirement conflict ─────────────────────────────────────

    def _check_safety(self, a: DocumentChunk, b: DocumentChunk) -> list[Conflict]:
        """
        If both chunks mention safety keywords but carry opposing polarity
        (one says 'must', the other says 'do not') → flag as critical.
        """
        conflicts = []
        if not (_has_keywords(a.content, _SAFETY_KEYWORDS) and
                _has_keywords(b.content, _SAFETY_KEYWORDS)):
            return conflicts

        # look for direct negation patterns
        must_re   = re.compile(r"\b(must|shall|always|required)\b", re.I)
        must_not_re = re.compile(
            r"\b(must not|shall not|do not|never|prohibited|forbidden)\b", re.I)

        a_must     = bool(must_re.search(a.content))
        a_must_not = bool(must_not_re.search(a.content))
        b_must     = bool(must_re.search(b.content))
        b_must_not = bool(must_not_re.search(b.content))

        contradicts = (a_must and b_must_not) or (a_must_not and b_must)
        if contradicts:
            conflicts.append(Conflict(
                conflict_type = ConflictType.SAFETY,
                severity      = ConflictSeverity.CRITICAL,
                description   = "Incompatible safety requirements detected.",
                chunk_a   = a,
                chunk_b   = b,
                snippet_a = _short_snippet(a.content),
                snippet_b = _short_snippet(b.content),
                context   = "One document mandates an action the other prohibits.",
                tags      = ["safety", "critical"],
            ))
        return conflicts

    # ── procedural conflict ─────────────────────────────────────────────

    def _check_procedural(self, a: DocumentChunk, b: DocumentChunk) -> list[Conflict]:
        """
        Detect step-order or conditional conflicts between procedures.
        Heuristic: both chunks are procedural, extract ordered steps,
        compare verb+object pairs for contradictions.
        """
        conflicts = []
        if not (_has_keywords(a.content, _PROCEDURE_KEYWORDS) and
                _has_keywords(b.content, _PROCEDURE_KEYWORDS)):
            return conflicts

        steps_a = self._extract_steps(a.content)
        steps_b = self._extract_steps(b.content)

        if not steps_a or not steps_b:
            return conflicts

        # Simple check: look for same noun with conflicting verbs
        contradicted = self._find_step_contradictions(steps_a, steps_b)
        if contradicted:
            conflicts.append(Conflict(
                conflict_type = ConflictType.PROCEDURAL,
                severity      = ConflictSeverity.HIGH,
                description   = f"Procedural conflict in steps: {contradicted}",
                chunk_a   = a,
                chunk_b   = b,
                snippet_a = _short_snippet(a.content),
                snippet_b = _short_snippet(b.content),
                context   = "Different procedures prescribe conflicting actions for the same component.",
                tags      = ["procedural"],
            ))
        return conflicts

    @staticmethod
    def _extract_steps(text: str) -> list[str]:
        """Split text into individual procedural steps."""
        # Try numbered steps first
        numbered = re.findall(r"(?:step\s*\d+[.:]?\s*|^\d+[.)]\s*)(.+)", text,
                               re.IGNORECASE | re.MULTILINE)
        if numbered:
            return [s.strip() for s in numbered]
        # Fall back: sentences containing procedure keywords
        sentences = re.split(r"[.;]\s+", text)
        return [s.strip() for s in sentences
                if _has_keywords(s, _PROCEDURE_KEYWORDS)]

    @staticmethod
    def _find_step_contradictions(steps_a: list[str], steps_b: list[str]) -> str:
        """
        Very lightweight contradiction heuristic:
        look for 'open'/'close', 'enable'/'disable', 'start'/'stop' pairs
        applied to the same noun in different step lists.
        """
        antonyms = [
            ("open",   "close"),
            ("enable", "disable"),
            ("start",  "stop"),
            ("on",     "off"),
            ("install","remove"),
            ("connect","disconnect"),
            ("increase","decrease"),
        ]
        # build (verb, following_noun) pairs per list
        def vn_pairs(steps):
            pairs = []
            for step in steps:
                tokens = step.lower().split()
                for i, tok in enumerate(tokens[:-1]):
                    pairs.append((tok, tokens[i+1]))
            return pairs

        pairs_a = vn_pairs(steps_a)
        pairs_b = vn_pairs(steps_b)

        for va, na in pairs_a:
            for vb, nb in pairs_b:
                if na != nb:
                    continue
                for w1, w2 in antonyms:
                    if (va == w1 and vb == w2) or (va == w2 and vb == w1):
                        return f"'{va} {na}' vs '{vb} {nb}'"
        return ""

    # ── semantic conflict (keyword-based fallback) ──────────────────────

    def _check_semantic(self, a: DocumentChunk, b: DocumentChunk) -> list[Conflict]:
        """
        Lightweight semantic check without embeddings:
        flag if chunks share significant topic overlap (same equipment terms)
        but use negating language differently.

        For production, replace with cosine similarity on your existing embeddings.
        """
        conflicts = []

        # Find shared significant nouns (≥5 chars, not stop words)
        _STOP = {"should", "would", "could", "which", "their", "there",
                  "where", "about", "these", "those"}
        words_a = {w.lower() for w in re.findall(r"\b[a-z]{5,}\b", a.content, re.I)
                   if w.lower() not in _STOP}
        words_b = {w.lower() for w in re.findall(r"\b[a-z]{5,}\b", b.content, re.I)
                   if w.lower() not in _STOP}

        overlap = words_a & words_b
        if len(overlap) < 4:
            return conflicts  # not enough topic overlap to matter

        # Check for negation asymmetry
        neg_re = re.compile(r"\b(not|never|no|without|except)\b", re.I)
        neg_a = len(neg_re.findall(a.content))
        neg_b = len(neg_re.findall(b.content))

        # Significant asymmetry in negation density
        total = neg_a + neg_b
        if total > 0 and abs(neg_a - neg_b) / total > 0.6:
            conflicts.append(Conflict(
                conflict_type = ConflictType.SEMANTIC,
                severity      = ConflictSeverity.MEDIUM,
                description   = (
                    "Semantic divergence: documents share topic "
                    f"({', '.join(list(overlap)[:5])}) but differ in negation pattern."
                ),
                chunk_a   = a,
                chunk_b   = b,
                snippet_a = _short_snippet(a.content),
                snippet_b = _short_snippet(b.content),
                context   = f"Shared terms: {', '.join(list(overlap)[:8])}",
                tags      = ["semantic"],
            ))
        return conflicts
