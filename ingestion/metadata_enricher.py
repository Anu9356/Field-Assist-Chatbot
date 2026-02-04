def enrich(chunks, document_name: str, bucket: str):
    for chunk in chunks:
        chunk["metadata"] = {
            "document": document_name,
            "bucket": bucket,
            "page": chunk["page"]
        }
    return chunks
