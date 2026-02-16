# ingestion/chunker.py
import re
from typing import List
import nltk
from nltk.tokenize import sent_tokenize

from api.logger import get_logger
from config import CHUNK_MAX_WORDS, CHUNK_OVERLAP_WORDS, CHUNK_MIN_WORDS

logger = get_logger("ingestion.chunker")

_TABLE_START_RE = re.compile(r"^\[TABLE\s+\d+\]\s*$", re.MULTILINE)


def _ensure_nltk_punkt() -> bool:
    try:
        nltk.data.find("tokenizers/punkt")
        return True
    except LookupError:
        pass
    try:
        nltk.data.find("tokenizers/punkt_tab")
        return True
    except LookupError:
        logger.warning("NLTK punkt tokenizer not found - using fallback splitting")
        return False


def _count_words(text: str) -> int:
    return len((text or "").split())


def _split_into_sentences(text: str) -> List[str]:
    if not text or not text.strip():
        return []
    if _ensure_nltk_punkt():
        try:
            return sent_tokenize(text)
        except Exception:
            logger.warning("NLTK sent_tokenize failed, using fallback")
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if s.strip()]


def _extract_table_blocks(text: str) -> List[str]:
    """
    Split text into blocks, where each [TABLE N]... block is preserved as a single unit.
    """
    if not _TABLE_START_RE.search(text or ""):
        return [text.strip()] if (text or "").strip() else []

    lines = (text or "").splitlines()
    blocks: List[str] = []
    cur: List[str] = []
    in_table = False

    def flush():
        nonlocal cur
        b = "\n".join(cur).strip()
        if b:
            blocks.append(b)
        cur = []

    for ln in lines:
        if _TABLE_START_RE.match(ln.strip()):
            # start new table block
            if cur:
                flush()
            in_table = True
            cur.append(ln)
            continue

        if in_table:
            cur.append(ln)
            # heuristic end of table: blank line after a table row region
            # (still keeps whole table together)
            if ln.strip() == "":
                flush()
                in_table = False
            continue

        # normal text
        cur.append(ln)

    flush()
    return blocks


def split_document(
    text: str,
    max_words: int = None,
    overlap_words: int = None,
    min_words: int = None,
) -> List[str]:
    max_words = max_words or CHUNK_MAX_WORDS
    overlap_words = overlap_words or CHUNK_OVERLAP_WORDS
    min_words = min_words or CHUNK_MIN_WORDS

    text = (text or "").strip()
    if not text:
        return []

    # 1) Preserve tables as blocks
    blocks = _extract_table_blocks(text)

    chunks: List[str] = []
    cur_words: List[str] = []

    def flush_chunk():
        nonlocal cur_words
        if not cur_words:
            return
        c = " ".join(cur_words).strip()
        if _count_words(c) >= min_words:
            chunks.append(c)
        # overlap
        if overlap_words > 0:
            ow = cur_words[-overlap_words:] if len(cur_words) > overlap_words else cur_words[:]
            cur_words = ow[:]
        else:
            cur_words = []

    # 2) For each block:
    #    - if it's a table block -> keep whole table together (don’t sentence-split)
    #    - else sentence split
    for b in blocks:
        if b.startswith("[TABLE"):
            # flush prose chunk, then add table as its own chunk (or split if huge)
            flush_chunk()
            if _count_words(b) <= max_words:
                chunks.append(b)
            else:
                # very large tables: split by lines but keep header rows repeated
                lines = b.splitlines()
                header = lines[:3]  # [TABLE], header row, separator
                body = lines[3:]
                buf = header[:]
                w = _count_words("\n".join(buf))
                for ln in body:
                    lw = _count_words(ln)
                    if w + lw > max_words and len(buf) > len(header):
                        chunks.append("\n".join(buf).strip())
                        buf = header[:]  # repeat header
                        w = _count_words("\n".join(buf))
                    buf.append(ln)
                    w += lw
                if len(buf) > len(header):
                    chunks.append("\n".join(buf).strip())
            continue

        # normal prose block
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
