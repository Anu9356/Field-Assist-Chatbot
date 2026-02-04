from metadata.repository import get_chunk_by_vector_id

def format_citations(results):
    citations = []

    for r in results:
        row = get_chunk_by_vector_id(r.id)
        if row:
            citations.append({
                "document": row.document_name,
                "page": row.page_number
            })

    return citations
