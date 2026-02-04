from metadata.postgres_client import get_chunk_by_chunk_id

def get_chunk_by_vector_id(vector_id: int):
    """
    In this POC, vector_id == chunk_id (1:1 mapping)
    """
    return get_chunk_by_chunk_id(vector_id)
