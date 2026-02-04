from ingestion.loader_factory import load_document
from ingestion.chunker import chunk_text
from ingestion.metadata_enricher import enrich
from embeddings.hf_embeddings import embed_chunks
from vectorstore.qdrant_client import store_vectors

def ingest(file_path: str, document_name: str, bucket: str):
    pages = load_document(file_path)
    chunks = chunk_text(pages)
    enriched_chunks = enrich(chunks, document_name, bucket)
    embedded_chunks = embed_chunks(enriched_chunks)
    store_vectors(embedded_chunks)
