# ingestion/relationship_builder.py

from typing import Optional
from metadata.db import _conn
from api.logger import get_logger

logger = get_logger("relationship.builder")


def determine_relationship_type(source_domain: str, target_domain: str) -> Optional[str]:
    """
    Decide relationship type based on domains
    """

    if source_domain == "workorders" and target_domain == "equipment_manual":
        return "workorder_references_manual"

    if source_domain == "safety_procedure" and target_domain == "procedure_documents":
        return "safety_references_procedure"

    return "shared_equipment"


def build_relationships_for_document(document_id: str):
    """Create document relationship rows based on shared equipment."""

    with _conn() as conn:
        with conn.cursor() as cur:

            cur.execute(
                "SELECT domain FROM documents WHERE document_id=%s;",
                (document_id,)
            )
            row = cur.fetchone()
            if not row:
                return

            source_domain = row[0]

            cur.execute(
                """
                SELECT DISTINCT d2.document_id, d2.domain, de1.equipment_id
                FROM document_equipment de1
                JOIN document_equipment de2
                    ON de1.equipment_id = de2.equipment_id
                JOIN documents d2
                    ON d2.document_id = de2.document_id
                WHERE de1.document_id = %s
                AND de2.document_id != %s;
                """,
                (document_id, document_id)
            )

            related_docs = cur.fetchall()

            for target_document_id, target_domain, equipment_id in related_docs:

                relationship_type = determine_relationship_type(
                    source_domain,
                    target_domain
                )

                if not relationship_type:
                    continue

                logger.info(
                    f"Inserting relationship {document_id} -> {target_document_id}"
                )

                cur.execute(
                    """
                   INSERT INTO document_relationships
                   (source_document_id, target_document_id, equipment_id, relationship_type)

                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (source_document_id, target_document_id, equipment_id, relationship_type)
                    DO NOTHING;
                    """,
                    (document_id, target_document_id, equipment_id , relationship_type)
                )

        conn.commit()  # 🔥 CRITICAL

    logger.info("Relationships built", extra={"document_id": document_id})
