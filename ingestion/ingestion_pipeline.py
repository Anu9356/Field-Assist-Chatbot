# ingestion/ingestion_pipeline.py
import hashlib
import os
from typing import Dict, Any, List

from api.logger import get_logger
from embeddings.hf_embeddings import embed_texts
from ingestion.chunker import split_document
from ingestion.domain_classifier import classify_document
from ingestion.equipment_linker import process_document_equipment
from ingestion.loader_factory import load_document
from ingestion.relationship_builder import build_relationships_for_document
from metadata.postgres_client import (
    chunk_exists,
    insert_document,
    upsert_chunk_metadata,
)
from rag.section_title import get_section
from vectorstore.qdrant_client import store_vectors
from config import VECTOR_VERSION, CHUNK_MAX_WORDS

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
    logger.info(
        "Loaded pages",
        extra={"pages": len(pages) if pages else 0, "file_path": file_path},
    )

    total_pages = len(pages) if pages else 0
    metadata["total_pages"] = total_pages

    full_text = "\n".join([p.get("text") or "" for p in pages])
    domain = classify_document(full_text)
    metadata["domain"] = domain

    bucket = metadata.get("bucket") or ""
    object_key = metadata.get("object_key") or metadata.get("document") or ""
    etag = metadata.get("etag") or ""

    metadata["document_id"] = _doc_id(bucket, object_key, etag)

    insert_document(
        document_id=metadata["document_id"],
        document_name=metadata.get("document"),
        bucket=bucket,
        object_key=object_key,
        etag=etag,
        domain=domain,
    )

    metadata["document_file_name"] = os.path.basename(metadata.get("document") or object_key or file_path)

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

            content_hash = _hash_text(f"{metadata.get('object_key')}|{page_no}|{idx}|{chunk_text_value}")

            if chunk_exists(content_hash):
                prev_chunk_text = chunk_text_value
                continue

            combined_text = (prev_chunk_text + "\n" + chunk_text_value) if prev_chunk_text else chunk_text_value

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

            all_chunks.append(
                {
                    "text": chunk_text_value,
                    "content_hash": content_hash,
                    "metadata": chunk_payload_meta,
                }
            )

            metadata_rows.append(
                {
                    "content_hash": content_hash,
                    "document_id": metadata.get("document_id"),
                    "document_name": metadata.get("document"),
                    "bucket": metadata.get("bucket"),
                    "object_key": metadata.get("object_key"),
                    "total_pages": metadata.get("total_pages"),
                    "page_number": page_no,
                    "chunk_length_chars": len(chunk_text_value),
                    "domain": domain,
                    "section_title": section_title,
                    "vector_version": VECTOR_VERSION,
                    "chunk_text": chunk_text_value,
                }
            )

            prev_chunk_text = chunk_text_value

    if not all_chunks:
        logger.info("No new chunks to ingest", extra={"document": metadata.get("document")})
        return {"status": "no_new_chunks", "document": metadata.get("document")}

    texts = [c["text"] for c in all_chunks]
    logger.info(
        "Embedding chunks",
        extra={"document": metadata.get("document"), "chunks": len(texts)},
    )

    embeddings = embed_texts(texts)
    if not embeddings or len(embeddings) != len(all_chunks):
        raise RuntimeError(
            f"Embedding generation failed or returned wrong count. chunks={len(all_chunks)} embeddings={len(embeddings or [])}"
        )

    for chunk, emb in zip(all_chunks, embeddings):
        chunk["embedding"] = emb

    logger.info("Storing vectors in Qdrant", extra={"chunks": len(all_chunks)})

    store_vectors(all_chunks)

    upsert_chunk_metadata(metadata_rows)
    logger.info("Chunk metadata upserted", extra={"rows": len(metadata_rows)})

    try:
        process_document_equipment(metadata.get("document_id"))
        logger.info("Equipment extraction completed", extra={"document_id": metadata.get("document_id")})
    except Exception:
        logger.exception("Equipment extraction failed", extra={"document_id": metadata.get("document_id")})

    try:
        build_relationships_for_document(metadata.get("document_id"))
        logger.info("Relationship building completed", extra={"document_id": metadata.get("document_id")})
    except Exception:
        logger.exception("Relationship building failed", extra={"document_id": metadata.get("document_id")})

    logger.info(
        "Ingestion completed",
        extra={
            "document": metadata.get("document"),
            "document_id": metadata.get("document_id"),
            "chunks": len(all_chunks),
            "domain": domain,
            "total_pages": total_pages,
        },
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
    **extra_metadata,
):
    resolved_object_key = object_key or document_name or os.path.basename(file_path)
    resolved_document_name = resolved_object_key

    metadata = {
        "document": resolved_document_name,
        "bucket": bucket,
        "object_key": resolved_object_key,
        "etag": etag,
        **extra_metadata,
    }
    return ingest_document(file_path, metadata)