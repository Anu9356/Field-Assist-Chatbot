# rag/section_title.py
import os
import re
from typing import Optional

from llm.grok_client import ask_grok


# Patterns commonly found in manuals
SECTION_PATTERNS = [
    # 5. TROUBLESHOOTING GUIDE
    re.compile(r"^\s*(\d+(\.\d+)*)\s+([A-Z][A-Z0-9 \-/]{4,})\s*$"),

    # 5.1 Cooling System Issues
    re.compile(r"^\s*(\d+(\.\d+)*)\s+([A-Z][A-Za-z0-9 \-/]{4,})\s*$"),

    # SECTION 3 - SAFETY
    re.compile(r"^\s*(SECTION|CHAPTER)\s+(\d+)\s*[:\-]?\s*(.+)\s*$", re.IGNORECASE),

    # ALL CAPS LINE (fallback heuristic)
    re.compile(r"^\s*([A-Z][A-Z0-9 \-/]{8,})\s*$"),
]


def _clean(s: str) -> str:
    """Normalize whitespace and clamp to a safe length."""
    s = (s or "").strip()
    s = re.sub(r"\s+", " ", s)
    return s[:160]


def heuristic_section(text: str) -> Optional[str]:
    """Infer a section title using regex heuristics."""
    if not text:
        return None

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    for ln in lines[:25]:
        ln = ln.replace("(cid:127)", "").strip()

        for pat in SECTION_PATTERNS:
            m = pat.match(ln)
            if not m:
                continue

            # Numeric section: 5 / 5.1
            if pat.pattern.startswith("^\\s*(\\d+"):
                num = m.group(1)
                title = m.group(3)
                return _clean(f"{num} {title}")

            # SECTION / CHAPTER
            if "SECTION" in pat.pattern or "CHAPTER" in pat.pattern:
                label = m.group(1).upper()
                num = m.group(2)
                title = m.group(3)
                return _clean(f"{label} {num} {title}")

            # ALL CAPS
            caps = m.group(1)
            if len(caps) >= 10:
                return _clean(caps)

    return None


def llm_section(text: str) -> Optional[str]:
    """Infer a section title using the LLM as fallback."""
    if not text or len(text.strip()) < 40:
        return None

    max_chars = int(os.getenv("SECTION_LLM_MAX_CHARS", "1200"))
    max_tokens = int(os.getenv("SECTION_LLM_MAX_TOKENS", "30"))
    temperature = float(os.getenv("SECTION_LLM_TEMPERATURE", "0.0"))

    sample = text.strip()[:max_chars]

    prompt = (
        "Extract the SECTION NUMBER AND TITLE from this technical manual text.\n"
        "Rules:\n"
        "- Return ONE combined section string\n"
        "- Include section number if present\n"
        "- Keep under 12 words\n"
        "- No quotes, no extra text\n\n"
        f"TEXT:\n{sample}"
    )

    try:
        section = ask_grok(
            prompt=prompt,
            temperature=temperature,
            max_tokens=max_tokens
        ).strip()

        section = _clean(section)

        if not section:
            return None
        if section.lower().startswith("insufficient"):
            return None

        return section

    except Exception:
        return None


def get_section(text: str) -> str:
    """
    Returns ONE combined section string:
    e.g. '5 TROUBLESHOOTING GUIDE'
         '5.1 Cooling System Issues'
         'SECTION 3 SAFETY'
    """
    h = heuristic_section(text)
    if h:
        return h

    use_llm = os.getenv("USE_LLM_SECTION_FALLBACK", "true").lower() in ("1", "true", "yes", "on")
    if use_llm:
        l = llm_section(text)
        if l:
            return l

    return "Unknown Section"
