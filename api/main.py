from fastapi import FastAPI, Request
from rag.rag_chain import rag_answer
from ingestion.ingestion_pipeline import ingest
from minio import Minio
import os
import tempfile

from config import (
    MINIO_ENDPOINT,
    MINIO_ACCESS_KEY,
    MINIO_SECRET_KEY
)

app = FastAPI()

minio_client = Minio(
    MINIO_ENDPOINT,
    access_key=MINIO_ACCESS_KEY,
    secret_key=MINIO_SECRET_KEY,
    secure=False
)

@app.post("/chat")
def chat(query: str):
    return rag_answer(query)

@app.post("/ingest/minio-event")
async def ingest_from_minio(event: Request):
    payload = await event.json()

    record = payload["Records"][0]
    bucket = record["s3"]["bucket"]["name"]
    object_name = record["s3"]["object"]["key"]

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
    tmp.close()  #  VERY IMPORTANT for Windows

    try:
        minio_client.fget_object(bucket, object_name, tmp.name)

        ingest(
            file_path=tmp.name,
            document_name=object_name,
            bucket=bucket
        )
    finally:
        os.remove(tmp.name)

    return {"status": "ingested", "file": object_name}


@app.get("/health")
def health():
    return {"status": "ok"}
