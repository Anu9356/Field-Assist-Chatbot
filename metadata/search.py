import re
from typing import Any, Dict, List, Optional
from psycopg2.extras import RealDictCursor
from api.logger import get_logger
from .db import _conn

logger = get_logger("metadata.search")

def _tokenize_for_ilike(q: str) -> List[str]:
    """Tokenize query for a conservative ILIKE fallback search."""
    q = (q or "").strip().lower()
    if not q: return []
    q = q.replace("l/min", "l min").replace("lpm", "lpm")
    q = q.replace("mω", "mohm").replace("mΩ", "mohm").replace("mohm", "mohm")
    q = q.replace("/", " ").replace("–", " ").replace("-", " ")
    
    raw = re.split(r"\s+", q)
    tokens: List[str] = []
    for t in raw:
        t = re.sub(r"[^\w.]", "", t)
        if len(t) >= 3: tokens.append(t)

    stop = {"what", "is", "the", "of", "for", "a", "an", "to", "in", "on", "and", "at", "during"}
    tokens = [t for t in tokens if t not in stop]

    out = []
    seen = set()
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
        if len(out) >= 8: break
    return out

def keyword_search_chunks(query: str, limit: int = 40, object_key: Optional[str] = None, document_name: Optional[str] = None) -> List[Dict[str, Any]]:
    """Search chunk_metadata using FTS with an ILIKE fallback."""
    q = (query or "").strip()
    if not q: return []

    where, params = [], []
    if object_key:
        where.append("object_key = %s")
        params.append(object_key)
    if document_name:
        where.append("document_name = %s")
        params.append(document_name)

    where.append("to_tsvector('english', chunk_text) @@ websearch_to_tsquery('english', %s)")
    params.append(q)

    where_sql = " AND ".join(where)
    sql = f"""
    SELECT *, ts_rank_cd(to_tsvector('english', chunk_text), websearch_to_tsquery('english', %s)) AS bm25_score
    FROM chunk_metadata WHERE {where_sql} ORDER BY bm25_score DESC LIMIT %s;
    """
    
    try:
        with _conn() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, [q] + params + [int(limit)])
                rows = cur.fetchall() or []
                if rows: return rows
    except Exception:
        logger.warning("Postgres FTS search failed; trying ILIKE fallback", exc_info=True)

    # ILIKE Fallback
    tokens = _tokenize_for_ilike(q)
    if not tokens: tokens = [q]

    sql2_where, params3 = [], []
    if object_key:
        sql2_where.append("object_key = %s")
        params3.append(object_key)
    if document_name:
        sql2_where.append("document_name = %s")
        params3.append(document_name)

    or_clauses = []
    for t in tokens:
        or_clauses.append("chunk_text ILIKE %s")
        params3.append(f"%{t}%")

    sql2_where.append("(" + " OR ".join(or_clauses) + ")")
    where2 = " AND ".join(sql2_where)

    sql2 = f"SELECT *, 0.0 AS bm25_score FROM chunk_metadata WHERE {where2} LIMIT %s;"
    params3.append(int(limit))

    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql2, params3)
            return cur.fetchall() or []
