# ingestion/minio_client.py
import os
import tempfile
from pathlib import Path
from typing import Optional, List
from datetime import timedelta

from minio import Minio
from minio.error import S3Error

from api.logger import get_logger

logger = get_logger("ingestion.minio_client")

ENDPOINT   = os.getenv("MINIO_ENDPOINT", "minio:9000")
ACCESS_KEY        = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
SECRET_KEY        = os.getenv("MINIO_SECRET_KEY", "miniopass")
SECURE            = os.getenv("MINIO_SECURE", "false").lower() in ("1", "true", "yes", "on")

try:
    minio_client = Minio(
        endpoint=ENDPOINT,
        access_key=ACCESS_KEY,
        secret_key=SECRET_KEY,
        secure=SECURE,
    )
except Exception as e:
    logger.error(f"Failed to initialize MinIO Client: {e}")
    raise

def ensure_bucket(bucket: str) -> None:
    """Ensure a bucket exists, creating it if necessary."""
    try:
        if not minio_client.bucket_exists(bucket):
            minio_client.make_bucket(bucket)
            logger.info("Created bucket", extra={"bucket": bucket})
    except S3Error:
        logger.error("Failed to ensure bucket", exc_info=True, extra={"bucket": bucket})
        raise


def download_object(bucket: str, object_key: str, dest_dir: Optional[str] = None) -> str:
    """Download a MinIO object to a local path and return that path."""
    dest_dir = dest_dir or tempfile.mkdtemp(prefix="minio-download-")
    Path(dest_dir).mkdir(parents=True, exist_ok=True)

    filename = Path(object_key).name
    local_path = str(Path(dest_dir) / filename)

    logger.info(
        "Downloading object from MinIO",
        extra={"bucket": bucket, "object_key": object_key, "local_path": local_path},
    )

    try:
        minio_client.fget_object(bucket, object_key, local_path)
        return local_path
    except S3Error:
        logger.error("MinIO download failed", exc_info=True, extra={"bucket": bucket, "object_key": object_key})
        raise


def upload_file(bucket: str, object_key: str, local_path: str, content_type: str = "application/pdf") -> None:
    """Upload a local file to MinIO."""
    ensure_bucket(bucket)

    local_path = str(Path(local_path).resolve())
    if not Path(local_path).is_file():
        raise FileNotFoundError(f"Local file not found: {local_path}")

    logger.info("Uploading file to MinIO", extra={"bucket": bucket, "object_key": object_key, "local_path": local_path})

    try:
        minio_client.fput_object(
            bucket_name=bucket,
            object_name=object_key,
            file_path=local_path,
            content_type=content_type,
        )
    except S3Error:
        logger.error("MinIO upload failed", exc_info=True, extra={"bucket": bucket, "object_key": object_key})
        raise


def delete_object(bucket: str, object_key: str) -> None:
    """Delete an object from MinIO."""
    logger.info("Deleting object from MinIO", extra={"bucket": bucket, "object_key": object_key})
    try:
        minio_client.remove_object(bucket, object_key)
    except S3Error:
        logger.error("MinIO delete failed", exc_info=True, extra={"bucket": bucket, "object_key": object_key})
        raise


def presigned_get_url(bucket: str, object_key: str, expiry_seconds: int = 3600) -> str:
    """Generate a presigned URL using the internal MinIO client.
    The URL will contain the internal hostname — use /proxy/file?bucket=..&key=.. 
    endpoint in FastAPI to serve it to the browser instead."""
    expires = timedelta(seconds=int(expiry_seconds))
    return minio_client.presigned_get_object(bucket, object_key, expires=expires)


def list_objects(bucket: str, prefix: Optional[str] = None) -> List[str]:
    """List object keys in a bucket, optionally filtered by prefix."""
    keys: List[str] = []
    try:
        for obj in minio_client.list_objects(bucket, prefix=prefix, recursive=True):
            keys.append(obj.object_name)
        return keys
    except S3Error:
        logger.error("MinIO list_objects failed", exc_info=True, extra={"bucket": bucket, "prefix": prefix})
        raise
