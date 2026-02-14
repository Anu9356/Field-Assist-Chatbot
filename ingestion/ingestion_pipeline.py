# ingestion/ingestion_pipeline.py
import hashlib
import os
from typing import Dict, Any, List
from ingestion.relationship_builder import build_relationships_for_document
from api.logger import get_logger
from ingestion.loader_factory import load_document
from ingestion.chunker import split_document
from ingestion.equipment_linker import process_document_equipment
from embeddings.hf_embeddings import embed_texts
from vectorstore.qdrant_client import store_vectors
from metadata.postgres_client import upsert_chunk_metadata, chunk_exists
from ingestion.domain_classifier import classify_document
from metadata.postgres_client import insert_document
from config import VECTOR_VERSION, CHUNK_MAX_WORDS

from rag.section_title import get_section

logger = get_logger("ingestion.pipeline")


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _doc_id(bucket: str, object_key: str, etag: str) -> str:
    raw = f"{bucket}|{object_key}|{etag}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _is_real_section(section: str) -> bool:
    return bool(section) and section != "Unknown Section"


def ingest_document(file_path: str, metadata: Dict[str, Any]):
    pages = load_document(file_path)
    logger.info(f"[Step 1] Loaded pages: {len(pages) if pages else 0} from file: {file_path}")


    total_pages = len(pages) if pages else 0
    metadata["total_pages"] = total_pages

    full_text = "\n".join([p.get("text") or "" for p in pages])

    domain = classify_document(full_text)
    metadata["domain"] = domain

    bucket = metadata.get("bucket") or ""
    object_key = metadata.get("object_key") or metadata.get("document") or ""
    etag = metadata.get("etag") or ""

    metadata["document_id"] = _doc_id(bucket, object_key, etag)
    # Store document-level metadata
    insert_document(
        document_id=metadata["document_id"],
        document_name=metadata.get("document"),
        bucket=bucket,
        object_key=object_key,
        etag=etag,
        domain=domain,
    )

    metadata["document_file_name"] = os.path.basename(
        metadata.get("document") or object_key or file_path
    )

  

    all_chunks: List[Dict[str, Any]] = []
    metadata_rows: List[Dict[str, Any]] = []

    last_section_global = "Unknown Section"

    for page in pages:
        page_no = page.get("page")
        text = page.get("text") or ""

        page_section = get_section(text)
        if _is_real_section(page_section):
            last_section_global = page_section

        current_section = last_section_global
        chunks = split_document(text, max_words=CHUNK_MAX_WORDS)

        prev_chunk_text = ""

        for idx, chunk_text_value in enumerate(chunks):
            if not chunk_text_value or not chunk_text_value.strip():
                prev_chunk_text = chunk_text_value or ""
                continue

            content_hash = _hash_text(
                f"{metadata.get('object_key')}|{page_no}|{idx}|{chunk_text_value}")

            if chunk_exists(content_hash):
                prev_chunk_text = chunk_text_value
                continue

            combined_text = (
                prev_chunk_text + "\n" + chunk_text_value
                if prev_chunk_text
                else chunk_text_value
            )

            candidate_section = get_section(combined_text)
            if _is_real_section(candidate_section):
                current_section = candidate_section
                last_section_global = candidate_section

            section_title = current_section or "Unknown Section"

            chunk_payload_meta = {
                **metadata,
                "page_number": page_no,
                "chunk_index": idx,
                "section_title": section_title,
            }

            all_chunks.append({
                "text": chunk_text_value,
                "content_hash": content_hash,
                "metadata": chunk_payload_meta,
            })

            metadata_rows.append({
                "content_hash": content_hash,
                "document_id": metadata.get("document_id"),
                "document_name": metadata.get("document"),
                "bucket": metadata.get("bucket"),
                "object_key": metadata.get("object_key"),
                "total_pages": metadata.get("total_pages"),
                "page_number": page_no,
                "chunk_length_chars": len(chunk_text_value),
                "domain": domain,               # <-- already there
                "section_title": section_title,
                "vector_version": VECTOR_VERSION,
                "chunk_text": chunk_text_value,
            })

            prev_chunk_text = chunk_text_value

    if not all_chunks:
        logger.info("No new chunks to ingest", extra={"document": metadata.get("document")})
        return {"status": "no_new_chunks", "document": metadata.get("document")}

    texts = [c["text"] for c in all_chunks]
    logger.info(f"[Step 2] Total chunks to embed: {len(texts)} for document: {metadata.get('document')}")

    try:
        embeddings = embed_texts(texts)
        logger.info(f"[Step 2] Embeddings generated for {len(embeddings)} chunks")
    except Exception as e:
        logger.exception(f"[Step 2] Failed to generate embeddings: {e}")
        embeddings = []

    for chunk, emb in zip(all_chunks, embeddings):
        chunk["embedding"] = emb

        # Log each chunk embedding info before storing
    logger.info(f"[Step 3] Storing {len(all_chunks)} chunks into Qdrant")

    for idx, chunk in enumerate(all_chunks):
        chunk_text_preview = chunk["text"][:50].replace("\n", " ")
        emb_len = len(chunk.get("embedding") or [])
        logger.debug(f"Chunk {idx}: text_preview='{chunk_text_preview}...', embedding_length={emb_len}")

    try:
        store_vectors(all_chunks)
        logger.info(f"[Step 3] Vectors stored successfully in Qdrant")
    except Exception as e:
        logger.exception(f"[Step 3] Failed to store vectors: {e}")

    # Upsert metadata after storing vectors
    upsert_chunk_metadata(metadata_rows)
    logger.info(f"[Step 3] Chunk metadata upserted for {len(metadata_rows)} chunks")
    # Step 4️⃣ Equipment extraction + linking
    try:
        process_document_equipment(metadata.get("document_id"))
        logger.info(
            f"[Step 4] Equipment extraction completed for document_id={metadata.get('document_id')}"
        )
    except Exception as e:
        logger.exception(
            f"[Step 4] Equipment extraction failed for document_id={metadata.get('document_id')}: {e}"
        )
    # Step 5️⃣ Build document relationships
    try:
        build_relationships_for_document(metadata.get("document_id"))
        logger.info(
            f"[Step 5] Relationship building completed for document_id={metadata.get('document_id')}"
        )
    except Exception as e:
        logger.exception(
            f"[Step 5] Relationship building failed for document_id={metadata.get('document_id')}: {e}"
        )

    logger.info(
        "Ingestion completed",
        extra={
            "document": metadata.get("document"),
            "document_id": metadata.get("document_id"),
            "chunks": len(all_chunks),
            "domain": domain,
            "total_pages": total_pages,
        }
    )

    return {
        "status": "ingested",
        "document": metadata.get("document"),
        "document_id": metadata.get("document_id"),
        "chunks": len(all_chunks),
        "domain": domain,
        "total_pages": total_pages,
    }


def ingest(
    file_path: str,
    document_name: str = None,
    bucket: str = None,
    object_key: str = None,
    etag: str = "",
    **extra_metadata
):
    # Source of truth:
    # - object_key must be the exact MinIO key
    # - document_name should match object_key to keep deletes consistent
    resolved_object_key = object_key or document_name or os.path.basename(file_path)
    resolved_document_name = resolved_object_key  # IMPORTANT: make deletes consistent

    metadata = {
        "document": resolved_document_name,
        "bucket": bucket,
        "object_key": resolved_object_key,
        "etag": etag,
        **extra_metadata,
    }
    return ingest_document(file_path, metadata)
