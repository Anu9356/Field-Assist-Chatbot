# ingestion/equipment_linker.py

import re
from typing import List, Dict
from metadata.db import _conn
from api.logger import get_logger
from typing import Optional




logger = get_logger("equipment.linker")


from llm.grok_client import ask_grok_json
from api.logger import get_logger

logger = get_logger("equipment.linker")


def extract_equipment_from_text(text: str) -> list:
    """
    Production-grade LLM extraction of equipment IDs/names.
    Called ONCE per document (not per chunk).
    """

    if not text or len(text.strip()) < 50:
        return []

    prompt = f"""
You are an industrial maintenance document analyzer.

Your task:
Extract all equipment identifiers or specific equipment names mentioned in the text.

STRICT RULES:
- Extract only real equipment IDs or names.
- Ignore generic words like: system, unit, process, procedure, equipment.
- Ignore section titles.
- Do NOT guess.
- Do NOT invent.
- Only extract what clearly exists in the text.
- Return STRICT valid JSON.

OUTPUT FORMAT:
{{
  "equipment": ["EQUIP-101", "PUMP-A1"]
}}

TEXT:
{text}
"""

    try:
        response = ask_grok_json(
            prompt=prompt,
            temperature=0.0,
            max_tokens=300
        )

        equipment_list = response.get("equipment", [])

        if not isinstance(equipment_list, list):
            return []

        # Clean + normalize
        cleaned = []
        for eq in equipment_list:
            if isinstance(eq, str):
                eq = eq.strip().upper()
                if len(eq) > 2:
                    cleaned.append(eq)

        return list(set(cleaned))

    except Exception as e:
        logger.error(
            "LLM equipment extraction failed, using regex fallback",
            extra={"error": str(e)}
        )

        # Regex fallback for industrial equipment patterns
        pattern = r'\b[A-Z]{2,}-?\d+[A-Z0-9-]*\b'
        matches = re.findall(pattern, text.upper())

        return list(set(matches))


# -------------------------------
# 2️⃣ Store equipment in DB
# -------------------------------
def upsert_equipment(equipment_names: List[str]) -> Dict[str, int]:
    """
    Insert equipment into table and return mapping:
    {equipment_name: equipment_id}
    """
    mapping = {}

    if not equipment_names:
        return mapping

    with _conn() as conn:
        with conn.cursor() as cur:
            for name in equipment_names:
                cur.execute(
                    """
                    INSERT INTO equipment (equipment_name)
                    VALUES (%s)
                    ON CONFLICT (equipment_name)
                    DO UPDATE SET equipment_name = EXCLUDED.equipment_name
                    RETURNING equipment_id;
                    """,
                    (name,)
                )
                equipment_id = cur.fetchone()[0]
                mapping[name] = equipment_id

    return mapping


# -------------------------------
# 3️⃣ Link document ↔ equipment
# -------------------------------
def link_document_equipment(document_id: str, equipment_ids: List[int]):
    """Create document-to-equipment links for the given ids."""
    if not equipment_ids:
        return

    with _conn() as conn:
        with conn.cursor() as cur:
            for eq_id in equipment_ids:
                cur.execute(
                    """
                    INSERT INTO document_equipment (document_id, equipment_id)
                    VALUES (%s, %s)
                    ON CONFLICT DO NOTHING;
                    """,
                    (document_id, eq_id)
                )

    logger.info(
        "Document linked to equipment",
        extra={"document_id": document_id, "equipment_count": len(equipment_ids)}
    )


# -------------------------------
# 4️⃣ Main function for one document
# -------------------------------
def process_document_equipment(document_id: str):
    """
    Production safe & idempotent:
    - No early skip
    - Extraction always runs
    - Duplicate links prevented by ON CONFLICT
    """

    # 1️⃣ Fetch representative text
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT chunk_text
                FROM chunk_metadata
                WHERE document_id=%s
                ORDER BY page_number
                LIMIT 15;
                """,
                (document_id,)
            )
            rows = cur.fetchall()

    if not rows:
        logger.info(
            "No chunks found for document",
            extra={"document_id": document_id}
        )
        return

    combined_text = "\n".join([r[0] for r in rows if r[0]])
    combined_text = combined_text[:6000]

    # 2️⃣ Call LLM OUTSIDE DB transaction
    equipment_list = extract_equipment_from_text(combined_text)

    if not equipment_list:
        logger.info(
            "No equipment detected",
            extra={"document_id": document_id}
        )
        return

    # 3️⃣ Upsert + link
    with _conn() as conn:
        with conn.cursor() as cur:

            mapping = {}

            for name in equipment_list:
                cur.execute(
                    """
                    INSERT INTO equipment (equipment_name)
                    VALUES (%s)
                    ON CONFLICT (equipment_name)
                    DO UPDATE SET equipment_name = EXCLUDED.equipment_name
                    RETURNING equipment_id;
                    """,
                    (name,)
                )
                equipment_id = cur.fetchone()[0]
                mapping[name] = equipment_id

            for eq_id in mapping.values():
                cur.execute(
                    """
                    INSERT INTO document_equipment (document_id, equipment_id)
                    VALUES (%s, %s)
                    ON CONFLICT DO NOTHING;
                    """,
                    (document_id, eq_id)
                )

    logger.info(
        "Equipment extraction complete",
        extra={
            "document_id": document_id,
            "equipment_count": len(equipment_list)
        }
    )
