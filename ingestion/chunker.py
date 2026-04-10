# ingestion/chunker.py
import re
from typing import List

import nltk
from nltk.tokenize import sent_tokenize

from api.logger import get_logger
from config import CHUNK_MAX_WORDS, CHUNK_OVERLAP_WORDS, CHUNK_MIN_WORDS

logger = get_logger("ingestion.chunker")

_TABLE_START_RE = re.compile(r"^\[TABLE\s+\d+\]\s*$", re.MULTILINE)

# ✅ NEW: detect short but high-value “spec / key-value” lines
_SPEC_SIGNAL_RE = re.compile(
    r"("
    r"\bFAD\b|free air delivery|"
    r"\bL\s*/\s*min\b|\bL/min\b|\bl/min\b|\bLPM\b|\blpm\b|"
    r"\bbar\b|\bkW\b|\bV\b|\bHz\b|\brpm\b|\bMΩ\b|\bMOhm\b|"
    r"\bWO-\d+\b|\bPT-[A-Z0-9-]+\b|\bEQ-\d+\b|\bSN-[A-Z0-9-]+\b|"
    r"next service|service due|operating hours|overhaul"
    r")",
    re.IGNORECASE,
)

def _ensure_nltk_punkt() -> bool:
    """Check for NLTK punkt resources; return False if missing."""
    try:
        nltk.data.find("tokenizers/punkt")
        return True
    except LookupError:
        pass
    try:
        nltk.data.find("tokenizers/punkt_tab")
        return True
    except LookupError:
        logger.warning("NLTK punkt tokenizer not found; using fallback splitting")
        return False

def _count_words(text: str) -> int:
    """Count whitespace-separated words in a string."""
    return len((text or "").split())

def _split_into_sentences(text: str) -> List[str]:
    """Split text into sentences using NLTK when available, else regex."""
    if not text or not text.strip():
        return []
    if _ensure_nltk_punkt():
        try:
            return sent_tokenize(text)
        except Exception:
            logger.warning("NLTK sent_tokenize failed; using fallback splitting")
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]

def _extract_table_blocks(text: str) -> List[str]:
    """Split text into blocks, keeping table sections intact."""
    if not _TABLE_START_RE.search(text or ""):
        return [text.strip()] if (text or "").strip() else []

    lines = (text or "").splitlines()
    blocks: List[str] = []
    cur: List[str] = []
    in_table = False

    def flush() -> None:
        nonlocal cur
        b = "\n".join(cur).strip()
        if b:
            blocks.append(b)
        cur = []

    for ln in lines:
        if _TABLE_START_RE.match(ln.strip()):
            if cur:
                flush()
            in_table = True
            cur.append(ln)
            continue

        if in_table:
            cur.append(ln)
            if ln.strip() == "":
                flush()
                in_table = False
            continue

        cur.append(ln)

    flush()
    return blocks

def _is_high_value_short_chunk(text: str) -> bool:
    """
    Keep short chunks if they look like key-value/spec lines.
    Examples: 'FAD: 850 L/min at 8 bar', 'Insulation resistance: 10 MΩ', 'WO-2024-009'
    """
    t = (text or "").strip()
    if not t:
        return False

    # key-value / spec-like formatting
    has_colon = ":" in t
    has_units_or_ids = bool(_SPEC_SIGNAL_RE.search(t))

    # if either is true, preserve it even if short
    return has_units_or_ids or (has_colon and len(t) > 10)

def split_document(
    text: str,
    max_words: int = None,
    overlap_words: int = None,
    min_words: int = None,
) -> List[str]:
    """Chunk a document into overlapping word windows with table handling."""
    max_words = max_words or CHUNK_MAX_WORDS
    overlap_words = overlap_words or CHUNK_OVERLAP_WORDS
    min_words = min_words or CHUNK_MIN_WORDS

    text = (text or "").strip()
    if not text:
        return []

    blocks = _extract_table_blocks(text)

    chunks: List[str] = []
    cur_words: List[str] = []

    def flush_chunk() -> None:
        nonlocal cur_words
        if not cur_words:
            return

        c = " ".join(cur_words).strip()
        wc = _count_words(c)

        # ✅ CHANGE: keep short chunk if it looks like a spec/key-value chunk
        if wc >= min_words or _is_high_value_short_chunk(c):
            chunks.append(c)

        if overlap_words > 0:
            ow = cur_words[-overlap_words:] if len(cur_words) > overlap_words else cur_words[:]
            cur_words = ow[:]
        else:
            cur_words = []

    for b in blocks:
        if b.startswith("[TABLE"):
            flush_chunk()
            if _count_words(b) <= max_words:
                chunks.append(b)
            else:
                lines = b.splitlines()
                header = lines[:3]
                body = lines[3:]
                buf = header[:]
                w = _count_words("\n".join(buf))
                for ln in body:
                    lw = _count_words(ln)
                    if w + lw > max_words and len(buf) > len(header):
                        chunks.append("\n".join(buf).strip())
                        buf = header[:]
                        w = _count_words("\n".join(buf))
                    buf.append(ln)
                    w += lw
                if len(buf) > len(header):
                    chunks.append("\n".join(buf).strip())
            continue

        sentences = _split_into_sentences(b)
        if not sentences:
            continue

        for s in sentences:
            sw = s.split()
            if not sw:
                continue
            if len(cur_words) + len(sw) > max_words:
                flush_chunk()
            cur_words.extend(sw)

    flush_chunk()
    return chunks
