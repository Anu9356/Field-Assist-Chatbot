# config.py
import os

# ============================================================================
# MinIO / Storage
# ============================================================================
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "minio:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "miniopass")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "equipments-manuals")
MINIO_SECURE = os.getenv("MINIO_SECURE", "false").lower() in ("true", "1", "yes")

# ============================================================================
# Postgres
# ============================================================================
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "postgres")
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_USER = os.getenv("POSTGRES_USER", "raguser")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "ragpassword")
POSTGRES_DB = os.getenv("POSTGRES_DB", "ragdb")

# ============================================================================
# Qdrant Vector Store
# ============================================================================
QDRANT_HOST = os.getenv("QDRANT_HOST", "qdrant")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "equipment_docs")
QDRANT_VECTOR_SIZE = int(os.getenv("QDRANT_VECTOR_SIZE", "384"))

# Legacy/alternative names (for backward compatibility)
QDRANT_URL = f"http://{QDRANT_HOST}:{QDRANT_PORT}"
VECTOR_DIM = QDRANT_VECTOR_SIZE
QDRANT_VACUUM_MIN_VECTOR_NUMBER = int(os.getenv("QDRANT_VACUUM_MIN_VECTOR_NUMBER", "10000"))
QDRANT_DELETED_THRESHOLD = float(os.getenv("QDRANT_DELETED_THRESHOLD", "0.2"))
QDRANT_DELETE_BY_OBJECT_KEY = os.getenv("QDRANT_DELETE_BY_OBJECT_KEY", "0") == "1"

# ============================================================================
# Embedding Model
# ============================================================================
EMBEDDING_MODEL = os.getenv(
    "EMBEDDING_MODEL",
    "sentence-transformers/all-MiniLM-L6-v2"
)
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))

# ============================================================================
# Chunking Strategy - OPTIMIZED FOR BETTER RETRIEVAL
# ============================================================================
CHUNK_MAX_WORDS = int(os.getenv("CHUNK_MAX_WORDS", "400"))
CHUNK_OVERLAP_WORDS = int(os.getenv("CHUNK_OVERLAP_WORDS", "50"))
CHUNK_MIN_WORDS = int(os.getenv("CHUNK_MIN_WORDS", "30"))

# ============================================================================
# Reranker - OPTIMIZED FOR BETTER RESULTS
# ============================================================================
RERANKER_MODEL = os.getenv(
    "RERANKER_MODEL",
    "cross-encoder/ms-marco-MiniLM-L-6-v2"
)
RERANKER_MIN_SCORE = float(os.getenv("RERANKER_MIN_SCORE", "-1.0"))
RERANKER_TOP_K = int(os.getenv("RERANKER_TOP_K", "5"))
RERANKER_BATCH_SIZE = int(os.getenv("RERANKER_BATCH_SIZE", "32"))

# ============================================================================
# LLM (Grok/Groq)
# ============================================================================
GROK_API_KEY = os.getenv("GROK_API_KEY", "")
GROK_MODEL = os.getenv("GROK_MODEL", "llama-3.1-8b-instant")

# ============================================================================
# Vector Versioning
# ============================================================================
VECTOR_VERSION = os.getenv("VECTOR_VERSION", "v1")

# ============================================================================
# Feature Flags
# ============================================================================
USE_RERANKER = os.getenv("USE_RERANKER", "true").lower() in ("true", "1", "yes")
ENABLE_CITATION_REPAIR = os.getenv("ENABLE_CITATION_REPAIR", "true").lower() in ("true", "1", "yes")
ENABLE_STRICT_CITATION_REFUSAL = os.getenv("ENABLE_STRICT_CITATION_REFUSAL", "false").lower() in ("true", "1", "yes")

PDF_EXTRACT_TABLES=os.getenv("PDF_EXTRACT_TABLES", "true")
PDF_OCR_FALLBACK=os.getenv("PDF_OCR_FALLBACK", "true")
PDF_OCR_MIN_TEXT_CHARS=os.getenv("PDF_OCR_MIN_TEXT_CHARS", "60")
PDF_OCR_DPI=os.getenv("PDF_OCR_DPI", "200")
PDF_OCR_ONLY_IF_IMAGES=os.getenv("PDF_OCR_ONLY_IF_IMAGES", "true")
PDF_OCR_IF_TABLE_FAILS=os.getenv("PDF_OCR_IF_TABLE_FAILS", "true")
PDF_OCR_IF_NO_TABLES=os.getenv("PDF_OCR_IF_NO_TABLES", "false")