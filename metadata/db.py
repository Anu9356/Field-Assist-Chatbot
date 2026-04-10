import os
from contextlib import contextmanager
from typing import Optional
import psycopg2
from psycopg2 import pool as psycopg2_pool

from api.logger import get_logger

logger = get_logger("metadata.db")

def _build_dsn() -> str:
    """Build a Postgres DSN from env vars or POSTGRES_URL."""
    dsn = (os.getenv("POSTGRES_URL") or "").strip()
    if dsn: return dsn
    host = os.getenv("POSTGRES_HOST", "postgres")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "ragdb")
    user = os.getenv("POSTGRES_USER", "raguser")
    pwd = os.getenv("POSTGRES_PASSWORD", "ragpassword")
    return f"postgresql://{user}:{pwd}@{host}:{port}/{db}"

_DSN: str = _build_dsn()
_pool: Optional[psycopg2_pool.SimpleConnectionPool] = None

def _get_pool() -> psycopg2_pool.SimpleConnectionPool:
    """Return (and lazily initialize) the global connection pool."""
    global _pool
    if _pool is None:
        try:
            host_part = _DSN.split("@", 1)[-1]
        except Exception:
            host_part = "unknown"
        logger.info("Initialising Postgres connection pool", extra={"dsn_host": host_part})
        _pool = psycopg2_pool.SimpleConnectionPool(minconn=1, maxconn=10, dsn=_DSN)
    return _pool

@contextmanager
def _conn():
    """Yield a pooled connection with automatic commit/rollback."""
    pool = _get_pool()
    conn = pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)
