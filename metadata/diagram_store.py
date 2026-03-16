# metadata/diagram_store.py
"""
ST-4.1.3 – Diagram index: DB schema + CRUD for per-page diagram metadata.
ST-4.1.4 – Retrieval helpers used by visual_retriever.py.
"""
import re
from typing import Any, Dict, List, Optional
from psycopg2.extras import RealDictCursor, execute_values

from api.logger import get_logger
from .db import _conn

logger = get_logger("metadata.diagram_store")

# ──────────────────────────────────────────────────────────────
# ST-4.1.3  Schema helpers
# ──────────────────────────────────────────────────────────────

def init_diagram_index():
    """Create diagram_index table and indexes (idempotent)."""
    ddl = """
    CREATE TABLE IF NOT EXISTS diagram_index (
        id              SERIAL PRIMARY KEY,
        document_id     TEXT        NOT NULL,
        document_name   TEXT,
        bucket          TEXT,
        object_key      TEXT,
        page_number     INT,
        diagram_types   TEXT[]      DEFAULT '{}',
        equipment_tags  TEXT[]      DEFAULT '{}',
        section_title   TEXT,
        has_images      BOOLEAN     DEFAULT FALSE,
        image_count     INT         DEFAULT 0,
        content_hash    TEXT,
        created_at      TIMESTAMPTZ DEFAULT NOW(),
        UNIQUE (document_id, page_number)
    );
    CREATE INDEX IF NOT EXISTS idx_diagram_index_doc_id
        ON diagram_index(document_id);
    CREATE INDEX IF NOT EXISTS idx_diagram_index_equipment_tags
        ON diagram_index USING GIN(equipment_tags);
    CREATE INDEX IF NOT EXISTS idx_diagram_index_diagram_types
        ON diagram_index USING GIN(diagram_types);
    CREATE INDEX IF NOT EXISTS idx_diagram_index_object_key
        ON diagram_index(object_key);
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
    logger.info("diagram_index table and indexes ensured")


# ──────────────────────────────────────────────────────────────
# Keyword patterns used during ingestion to tag diagram pages
# ──────────────────────────────────────────────────────────────
_DIAGRAM_TYPE_PAGE_PATTERNS: List[tuple] = [
    ("wiring",       re.compile(r"\b(wiring|electrical\s+diagram|circuit\s+diagram|wiring\s+diagram)\b", re.IGNORECASE)),
    ("hydraulic",    re.compile(r"\b(hydraulic|fluid\s+circuit|oil\s+circuit)\b", re.IGNORECASE)),
    ("installation", re.compile(r"\b(installation|mounting\s+bracket|mounting\s+drawing|install\s+diagram)\b", re.IGNORECASE)),
    ("piping",       re.compile(r"\b(piping|p&id|pipe\s+diagram|piping\s+diagram)\b", re.IGNORECASE)),
    ("parts",        re.compile(r"\b(parts\s+breakdown|exploded\s+view|assembly\s+drawing|spare\s+parts\s+diagram)\b", re.IGNORECASE)),
    ("layout",       re.compile(r"\b(layout|floor\s+plan|site\s+plan|arrangement\s+drawing)\b", re.IGNORECASE)),
    ("flow",         re.compile(r"\b(flow\s+diagram|flow\s+chart|block\s+diagram|process\s+flow)\b", re.IGNORECASE)),
    ("general",      re.compile(r"\b(figure|fig\.|drawing|schematic|diagram|illustration)\b", re.IGNORECASE)),
]

_EQUIPMENT_TAG_RE = re.compile(
    r"\b([A-Z]{1,4}-\d{1,6}[A-Z]?|AC-\d{3,6}X|[A-Z]{2,5}\d{2,6}|S-\d{1,4})\b",
    re.IGNORECASE,
)


def detect_diagram_types_from_text(text: str) -> List[str]:
    """Return list of diagram type tags found in *text*."""
    found = []
    for dtype, pattern in _DIAGRAM_TYPE_PAGE_PATTERNS:
        if pattern.search(text or ""):
            found.append(dtype)
    # remove "general" if more specific types are present
    if len(found) > 1 and "general" in found:
        found.remove("general")
    return list(dict.fromkeys(found))


def extract_equipment_tags_from_text(text: str) -> List[str]:
    """Return deduplicated uppercase equipment IDs found in *text*."""
    return list(dict.fromkeys(m.upper() for m in _EQUIPMENT_TAG_RE.findall(text or "")))


# ──────────────────────────────────────────────────────────────
# ST-4.1.3  Write helpers
# ──────────────────────────────────────────────────────────────

def upsert_diagram_page(
    document_id: str,
    document_name: Optional[str],
    bucket: Optional[str],
    object_key: Optional[str],
    page_number: int,
    diagram_types: List[str],
    equipment_tags: List[str],
    section_title: Optional[str] = None,
    has_images: bool = False,
    image_count: int = 0,
    content_hash: Optional[str] = None,
) -> None:
    """Insert or update a diagram-index row for a single PDF page."""
    sql = """
    INSERT INTO diagram_index
        (document_id, document_name, bucket, object_key, page_number,
         diagram_types, equipment_tags, section_title,
         has_images, image_count, content_hash)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (document_id, page_number)
    DO UPDATE SET
        diagram_types  = EXCLUDED.diagram_types,
        equipment_tags = EXCLUDED.equipment_tags,
        section_title  = EXCLUDED.section_title,
        has_images     = EXCLUDED.has_images,
        image_count    = EXCLUDED.image_count,
        content_hash   = EXCLUDED.content_hash;
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (
                document_id, document_name, bucket, object_key, page_number,
                diagram_types, equipment_tags, section_title,
                has_images, image_count, content_hash,
            ))


# ──────────────────────────────────────────────────────────────
# ST-4.1.4  Read helpers used by visual_retriever
# ──────────────────────────────────────────────────────────────

def search_diagram_pages(
    equipment_tags: Optional[List[str]] = None,
    diagram_types: Optional[List[str]] = None,
    limit: int = 6,
) -> List[Dict[str, Any]]:
    """
    Return diagram_index rows that match the given equipment tags and/or
    diagram types.  Uses GIN overlap (&&) operators so that a query for
    ["TSC-89"] also returns pages tagged ["TSC-89", "EQ-001"].
    Falls back to all diagram pages (image-only filter) when both lists
    are empty.
    """
    conditions: List[str] = []
    params: List[Any] = []

    if equipment_tags:
        conditions.append("equipment_tags && %s::text[]")
        params.append(equipment_tags)

    if diagram_types and diagram_types != ["general"]:
        conditions.append("diagram_types && %s::text[]")
        params.append(diagram_types)

    # Require at least a known diagram type or image presence
    if not conditions:
        conditions.append("(has_images = TRUE OR array_length(diagram_types, 1) > 0)")

    where_clause = " AND ".join(conditions)
    sql = f"""
    SELECT id, document_id, document_name, bucket, object_key,
           page_number, diagram_types, equipment_tags, section_title,
           has_images, image_count, content_hash
    FROM   diagram_index
    WHERE  {where_clause}
    ORDER  BY
        (CASE WHEN %s::text[] IS NOT NULL AND equipment_tags && %s::text[] THEN 2 ELSE 0 END
         + CASE WHEN has_images THEN 1 ELSE 0 END) DESC,
        page_number ASC
    LIMIT  %s;
    """
    # scoring params (equipment_tags twice for the ORDER BY expression)
    params += [equipment_tags, equipment_tags, limit]

    try:
        with _conn() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, params)
                rows = cur.fetchall() or []
                return [dict(r) for r in rows]
    except Exception:
        logger.exception("diagram_index search failed")
        return []


def get_all_diagram_pages_for_document(document_id: str) -> List[Dict[str, Any]]:
    """Return all diagram-index rows for a document (used for 'not found' suggestions)."""
    sql = """
    SELECT page_number, diagram_types, equipment_tags, section_title, has_images
    FROM   diagram_index
    WHERE  document_id = %s
    ORDER  BY page_number ASC;
    """
    try:
        with _conn() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, (document_id,))
                return [dict(r) for r in (cur.fetchall() or [])]
    except Exception:
        logger.exception("diagram_index doc fetch failed")
        return []