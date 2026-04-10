# ingestion/txt_loader.py
"""
Plain-text (.txt / .md) ingestion with section-aware splitting + SUMMARY chunk.

Key improvement:
- Fact-line regex now captures "L/min", "LPM", "FAD", and patterns like "850 L/min at 8 bar"
"""

import re
import time
from pathlib import Path
from typing import List, Dict, Any

from api.logger import get_logger

logger = get_logger("ingestion.txt_loader")

_RE_SEPARATOR  = re.compile(r"^[-=]{20,}\s*$", re.MULTILINE)
_RE_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)

# ✅ Updated: capture L/min, LPM, FAD, and flow-rate expressions reliably
_RE_FACT_LINE = re.compile(
    r"("
    r"\d{1,4}[.,]\d+"                             # decimal numbers
    r"|\b>\s*\d+"                                 # > 10
    r"|\b<\s*\d+"                                 # < 5
    r"|\d+\s*(?:kW|bar|A|Hz|V|kg|dB|hrs?|mm|°C|MOhm|Amp|pcs|rpm)\b"
    r"|\d+\s*(?:L\s*/\s*min|L/min|l/min|LPM|lpm)\b"  # ✅ L/min & LPM
    r"|\bFAD\b|\bfree air delivery\b"             # ✅ spec keyword
    r"|WO-\d+"
    r"|PT-[A-Z0-9-]+"
    r"|EQ-\d+"
    r"|SN-[A-Z0-9-]+"
    r"|\b\d{1,2}\s+\w+\s+\d{4}\b"                 # dates like 01 April 2025
    r"|\d{1,2}[-/]\w+[-/]\d{4}"                   # other date formats
    r"|overhaul due"
    r"|next major"
    r"|operating hours"
    r"|service contract"
    r"|warranty"
    r")",
    re.IGNORECASE,
)

def _extract_facts(text: str, max_facts: int = 80) -> List[str]:
    """Extract high-signal fact lines from text."""
    facts: List[str] = []
    for ln in text.splitlines():
        stripped = ln.strip()
        if stripped and len(stripped) > 8 and _RE_FACT_LINE.search(stripped):
            facts.append(stripped)
            if len(facts) >= max_facts:
                break
    return facts

def _split_by_separators(text: str) -> List[Dict]:
    """Split text into sections using separator lines as boundaries."""
    lines = text.splitlines()
    sections: List[Dict] = []
    current_heading = "Document Overview"
    current_lines: List[str] = []
    i = 0

    while i < len(lines):
        line = lines[i].rstrip()
        if _RE_SEPARATOR.match(line) and i + 1 < len(lines):
            candidate = lines[i + 1].strip()
            if candidate and len(candidate) < 120 and not _RE_SEPARATOR.match(candidate):
                body = "\n".join(current_lines).strip()
                if body:
                    sections.append({"heading": current_heading, "text": body})
                current_heading = candidate
                current_lines = []
                i += 2
                if i < len(lines) and _RE_SEPARATOR.match(lines[i].rstrip()):
                    i += 1
                continue
        current_lines.append(line)
        i += 1

    body = "\n".join(current_lines).strip()
    if body:
        sections.append({"heading": current_heading, "text": body})
    return sections

def _split_by_markdown(text: str) -> List[Dict]:
    """Split Markdown text into heading-based sections."""
    chunks = re.split(r"(?m)^(#{1,3}\s+.+)$", text)
    if len(chunks) <= 1:
        return []

    sections: List[Dict] = []
    preamble = chunks[0].strip()
    if preamble:
        sections.append({"heading": "Document Overview", "text": preamble})

    for idx in range(1, len(chunks) - 1, 2):
        heading = chunks[idx].lstrip("#").strip()
        body = chunks[idx + 1].strip() if idx + 1 < len(chunks) else ""
        if body:
            sections.append({"heading": heading, "text": f"{chunks[idx]}\n\n{body}"})
    return sections

def load_txt(path: str, encoding: str = "utf-8") -> List[Dict[str, Any]]:
    """Load a plain-text file into sectioned page dictionaries."""
    start = time.perf_counter()
    path_obj = Path(path).resolve()

    if not path_obj.is_file():
        raise FileNotFoundError(f"Text file not found: {path}")

    text = ""
    for enc in (encoding, "latin-1", "utf-8-sig", "utf-8"):
        try:
            text = path_obj.read_text(encoding=enc)
            break
        except (UnicodeDecodeError, LookupError):
            continue

    if not text:
        logger.warning("Could not read file", extra={"path": str(path_obj)})
        return [{"page": 1, "text": "", "source_type": "txt", "section_heading": ""}]

    sections = _split_by_separators(text) or _split_by_markdown(text) or [{"heading": "", "text": text.strip()}]

    first_lines = sections[0]["text"].splitlines()
    header_lines = [l.strip() for l in first_lines if l.strip()][:6]
    doc_header = " | ".join(header_lines)

    all_facts = _extract_facts(text, max_facts=80)
    summary_lines = [
        f"SUMMARY – {sections[0]['heading']}",
        f"[Doc: {doc_header}]",
        "",
        "Key facts extracted from this document:",
    ] + [f"  • {f}" for f in all_facts]
    summary_text = "\n".join(summary_lines)

    pages: List[Dict[str, Any]] = []
    pages.append({
        "page":            1,
        "text":            summary_text,
        "source_type":     "txt",
        "section_heading": f"SUMMARY – {sections[0]['heading']}",
    })

    for idx, sec in enumerate(sections, start=2):
        if doc_header:
            chunk_text = f"[Doc: {doc_header}]\n\n{sec['heading']}\n\n{sec['text']}"
        else:
            chunk_text = f"{sec['heading']}\n\n{sec['text']}"
        pages.append({
            "page":            idx,
            "text":            chunk_text,
            "source_type":     "txt",
            "section_heading": sec["heading"],
        })

    logger.info("Text file loaded", extra={"sections": len(pages), "time_s": round(time.perf_counter() - start, 2)})
    return pages
