# ingestion/minio_client.py
import os
import tempfile
from pathlib import Path
from typing import Optional, List
from datetime import timedelta  # ADD THIS IMPORT

from minio import Minio
from minio.error import S3Error

from api.logger import get_logger

logger = get_logger("ingestion.minio_client")


def _get_client() -> Minio:
    endpoint = os.getenv("MINIO_ENDPOINT", "minio:9000")
    access_key = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
    secret_key = os.getenv("MINIO_SECRET_KEY", "miniopass")
    secure = os.getenv("MINIO_SECURE", "false").lower() in ("1", "true", "yes", "on")

    return Minio(
        endpoint=endpoint,
        access_key=access_key,
        secret_key=secret_key,
        secure=secure
    )


def ensure_bucket(bucket: str) -> None:
    client = _get_client()
    try:
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)
            logger.info("Created bucket", extra={"bucket": bucket})
    except S3Error:
        logger.error("Failed to ensure bucket", exc_info=True, extra={"bucket": bucket})
        raise


def download_object(bucket: str, object_key: str, dest_dir: Optional[str] = None) -> str:
    client = _get_client()

    dest_dir = dest_dir or tempfile.mkdtemp(prefix="minio-download-")
    Path(dest_dir).mkdir(parents=True, exist_ok=True)

    filename = Path(object_key).name
    local_path = str(Path(dest_dir) / filename)

    logger.info("Downloading object from MinIO", extra={"bucket": bucket, "object_key": object_key, "local_path": local_path})

    try:
        client.fget_object(bucket, object_key, local_path)
        return local_path
    except S3Error:
        logger.error("MinIO download failed", exc_info=True, extra={"bucket": bucket, "object_key": object_key})
        raise


def upload_file(bucket: str, object_key: str, local_path: str, content_type: str = "application/pdf") -> None:
    client = _get_client()
    ensure_bucket(bucket)

    local_path = str(Path(local_path).resolve())
    if not Path(local_path).is_file():
        raise FileNotFoundError(f"Local file not found: {local_path}")

    logger.info("Uploading file to MinIO", extra={"bucket": bucket, "object_key": object_key, "local_path": local_path})

    try:
        client.fput_object(
            bucket_name=bucket,
            object_name=object_key,
            file_path=local_path,
            content_type=content_type
        )
    except S3Error:
        logger.error("MinIO upload failed", exc_info=True, extra={"bucket": bucket, "object_key": object_key})
        raise


def delete_object(bucket: str, object_key: str) -> None:
    client = _get_client()

    logger.info("Deleting object from MinIO", extra={"bucket": bucket, "object_key": object_key})
    try:
        client.remove_object(bucket, object_key)
    except S3Error:
        logger.error("MinIO delete failed", exc_info=True, extra={"bucket": bucket, "object_key": object_key})
        raise


def presigned_get_url(bucket: str, object_key: str, expiry_seconds: int = 3600) -> str:
    """
    Generate presigned GET URL for an object.
    
    Args:
        bucket: MinIO bucket name
        object_key: Object key/path
        expiry_seconds: URL expiry time in seconds (default 1 hour)
    
    Returns:
        Presigned URL string
    """
    client = _get_client()
    
    # FIX: Convert seconds to timedelta object
    expires = timedelta(seconds=expiry_seconds)
    
    return client.presigned_get_object(bucket, object_key, expires=expires)


def list_objects(bucket: str, prefix: Optional[str] = None) -> List[str]:
    """
    Returns object keys in a bucket (optionally filtered by prefix).
    Used by /admin/reindex.
    """
    client = _get_client()
    keys: List[str] = []

    try:
        for obj in client.list_objects(bucket, prefix=prefix, recursive=True):
            keys.append(obj.object_name)
        return keys
    except S3Error:
        logger.error("MinIO list_objects failed", exc_info=True, extra={"bucket": bucket, "prefix": prefix})
        raise