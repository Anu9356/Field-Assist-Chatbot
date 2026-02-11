# config.py
import os
import hashlib
import builtins
from dotenv import load_dotenv

load_dotenv()

ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# MinIO
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "minio:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "equipment-manuals")
MINIO_SECURE = os.getenv("MINIO_SECURE", "false").lower() in ("true", "1", "yes", "on")

# Qdrant
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "fieldassist_docs")

# Embeddings
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
EMBEDDING_BATCH_SIZE = builtins.int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))
VECTOR_DIM = builtins.int(os.getenv("VECTOR_DIM", "384"))
CHUNK_MAX_WORDS = builtins.int(os.getenv("CHUNK_MAX_WORDS", "200"))

def compute_vector_version() -> str:
    raw = f"{EMBEDDING_MODEL}|dim={VECTOR_DIM}|chunk_words={CHUNK_MAX_WORDS}|norm=true"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]

VECTOR_VERSION = os.getenv("VECTOR_VERSION") or compute_vector_version()

# Domain / section extraction toggles
DEFAULT_DOMAIN = os.getenv("DEFAULT_DOMAIN", "equipment_manual")
USE_LLM_SECTION_FALLBACK = os.getenv("USE_LLM_SECTION_FALLBACK", "false").lower() in ("true", "1", "yes", "on")

# Postgres
POSTGRES_URL = os.getenv("POSTGRES_URL", "postgresql://postgres:postgres@localhost:5432/fieldassist")

# Reranker
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
RERANKER_TOP_K = builtins.int(os.getenv("RERANKER_TOP_K", "5"))
RERANKER_MIN_SCORE = float(os.getenv("RERANKER_MIN_SCORE", "0.2"))
RERANKER_BATCH_SIZE = builtins.int(os.getenv("RERANKER_BATCH_SIZE", "16"))

# OCR
USE_GPU_FOR_OCR = os.getenv("USE_GPU_FOR_OCR", "false").lower() in ("true", "1", "yes", "on")
OCR_MIN_CONFIDENCE = float(os.getenv("OCR_MIN_CONFIDENCE", "0.4"))

# LLM
GROK_API_KEY = os.getenv("GROK_API_KEY")
GROK_MODEL = os.getenv("GROK_MODEL", "llama-3.1-8b-instant")

if not GROK_API_KEY:
    raise ValueError("GROK_API_KEY is required but not set in environment variables")

if not MINIO_ACCESS_KEY or not MINIO_SECRET_KEY:
    raise ValueError("MinIO credentials (MINIO_ACCESS_KEY / MINIO_SECRET_KEY) are missing")
