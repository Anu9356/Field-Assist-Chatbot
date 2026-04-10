from typing import Any, Dict, List
from psycopg2.extras import RealDictCursor
from api.logger import get_logger
from .db import _conn

logger = get_logger("metadata.documents")

def insert_document(document_id: str, document_name: str, bucket: str, object_key: str, etag: str, domain: str) -> None:
    """Insert or update a document row."""
    q = """
    INSERT INTO documents (document_id, document_name, bucket, object_key, etag, domain, created_at, updated_at)
    VALUES (%(document_id)s, %(document_name)s, %(bucket)s, %(object_key)s, %(etag)s, %(domain)s, NOW(), NOW())
    ON CONFLICT (document_id) DO UPDATE SET
        document_name = EXCLUDED.document_name, bucket = EXCLUDED.bucket, object_key = EXCLUDED.object_key,
        etag = EXCLUDED.etag, domain = EXCLUDED.domain, updated_at = NOW();
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(q, {
                "document_id": document_id, "document_name": document_name, "bucket": bucket,
                "object_key": object_key, "etag": etag, "domain": domain,
            })
    logger.info("Document metadata inserted/updated", extra={"document_id": document_id})

def fetch_related_document_ids(document_ids: List[str]) -> List[str]:
    """Fetch related document ids via document_relationships."""
    if not document_ids: return []
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT
                    CASE WHEN source_document_id = ANY(%s) THEN target_document_id ELSE source_document_id END AS related_document_id
                FROM document_relationships
                WHERE source_document_id = ANY(%s) OR target_document_id = ANY(%s);
                """,
                (document_ids, document_ids, document_ids)
            )
            rows = cur.fetchall()
    return [r[0] for r in rows if r[0] not in document_ids]

def fetch_domains_by_document_ids(document_ids: List[str]) -> Dict[str, str]:
    """Return a mapping of document_id to domain."""
    if not document_ids: return {}
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT document_id, domain FROM documents WHERE document_id = ANY(%s)", (document_ids,))
            return {row[0]: row[1] for row in (cur.fetchall() or [])}

def delete_document_cascade(object_key: str, delete_vectors_callback=None) -> Dict[str, Any]:
    """Cascade delete a document and related records by object key."""
    result = {
        "object_key": object_key,
        "deleted": {"chunk_metadata": 0, "document_relationships": 0, "document_equipment": 0, "documents": 0, "orphaned_equipment": 0, "vectors": 0},
        "document_ids": [], "content_hashes": [],
    }
    
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # 1. Find document_ids
            cur.execute("SELECT DISTINCT document_id FROM chunk_metadata WHERE object_key = %s", (object_key,))
            document_ids = [row["document_id"] for row in cur.fetchall() if row["document_id"]]
            result["document_ids"] = document_ids
            
            if not document_ids:
                # Handle orphaned chunks
                cur.execute("SELECT content_hash FROM chunk_metadata WHERE object_key = %s", (object_key,))
                content_hashes = [row["content_hash"] for row in cur.fetchall()]
                result["content_hashes"] = content_hashes
                
                cur.execute("DELETE FROM chunk_metadata WHERE object_key = %s", (object_key,))
                result["deleted"]["chunk_metadata"] = cur.rowcount
                
                if delete_vectors_callback and content_hashes:
                    try:
                        delete_vectors_callback(content_hashes)
                        result["deleted"]["vectors"] = len(content_hashes)
                    except Exception:
                        logger.exception("Vector deletion callback failed")
                return result
            
            # 2. Collect hashes for Vector deletion
            cur.execute("SELECT content_hash FROM chunk_metadata WHERE document_id = ANY(%s)", (document_ids,))
            content_hashes = [row["content_hash"] for row in cur.fetchall()]
            result["content_hashes"] = content_hashes
            
            # 3. Relationships
            cur.execute("DELETE FROM document_relationships WHERE source_document_id = ANY(%s) OR target_document_id = ANY(%s)", (document_ids, document_ids))
            result["deleted"]["document_relationships"] = cur.rowcount
            
            # 4. Equipment IDs
            cur.execute("SELECT equipment_id FROM document_equipment WHERE document_id = ANY(%s)", (document_ids,))
            equipment_ids = [row["equipment_id"] for row in cur.fetchall()]
            
            # 5. Document Equipment Links
            cur.execute("DELETE FROM document_equipment WHERE document_id = ANY(%s)", (document_ids,))
            result["deleted"]["document_equipment"] = cur.rowcount
            
            # 6. Chunks
            cur.execute("DELETE FROM chunk_metadata WHERE document_id = ANY(%s)", (document_ids,))
            result["deleted"]["chunk_metadata"] = cur.rowcount
            
            # 7. Document
            cur.execute("DELETE FROM documents WHERE document_id = ANY(%s)", (document_ids,))
            result["deleted"]["documents"] = cur.rowcount
            
            # 8. Orphaned Equipment
            if equipment_ids:
                cur.execute("""
                    DELETE FROM equipment WHERE equipment_id = ANY(%s)
                    AND NOT EXISTS (SELECT 1 FROM document_equipment WHERE equipment_id = equipment.equipment_id)
                """, (equipment_ids,))
                result["deleted"]["orphaned_equipment"] = cur.rowcount
                
    # 9. Vectors
    if delete_vectors_callback and content_hashes:
        try:
            delete_vectors_callback(content_hashes)
            result["deleted"]["vectors"] = len(content_hashes)
        except Exception:
            logger.exception("Vector deletion callback failed")
            
    return result
