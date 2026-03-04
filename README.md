
---

## 📂 Project Folder Structure

field-assist/
├── api/
│ ├── main.py # FastAPI app & routes
│ └── logger.py # Central logging
│
├── ingestion/
│ ├── ingestion_pipeline.py # Load → chunk → embed → store
│ ├── loader_factory.py # Document loaders (PDF, DOCX, etc.)
│ ├── pdf_loader.py
│ ├── domain_classifier.py # Domain tagging (POC-safe)
│ └── minio_client.py # MinIO download & utilities
  └── domain_schema.py
  └── chunker.py
  └── image_loader.py
  └── metadata_enricher.py
  └── relationship_builder.py
│ └── equipment_linker.py
  └── xlsx_loader.py          
│ ├── docx_loader.py          
│ └── loader_factory.py       

├── retrieval/
│ ├── retriever.py # Dense retrieval from Qdrant
│ └── reranker.py # Optional cross-encoder reranking
│
├── rag/
│ └── rag_chain.py # End-to-end RAG pipeline
│ └── citation_formatter.py
  └── pdf_highlighter.py
  └── section_title.py
  └──conflict_detector.py
  └──conflict_presenter.py
  └──query_intent.py
  └──conflict_resolver.py


├── embeddings/
│ └── hf_embeddings.py # HuggingFace embeddings (CPU)
│ 

├── vectorstore/
│ └── qdrant_client.py # Qdrant connection & operations
│
├── metadata/
│ └── postgres.py # Chunk metadata persistence
│
├── llm/
  └──grok_client.py

├── config.py # Centralized configuration
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── README.md
├── .env
└── .gitignore
└── .dockerignore
# This is if minio ingestion fails 
When will you need to run manual commands in future?

Almost never. You only need manual commands when something breaks the normal automation.
You will need manual commands if any of these happen:
-You removed minio-init service
-You changed bucket name in .env but didn’t update minio-init
-You deleted the MinIO volume (minio_data) and want to re-bootstrap immediately
-You changed webhook target/token and want to re-attach quickly
-You upgraded/downgraded MinIO/mc and events got misconfigured

A.The only two manual commands you should keep saved run this in cmd when ingestion fails.
#Check events
 docker compose run --rm minio-init sh -lc "mc event list local/equipments-manuals"
#Re-attach events (emergency only)
docker compose run --rm minio-init sh -lc "
mc event remove --force local/equipments-manuals || true &&
mc event add local/equipments-manuals arn:minio:sqs::ingest:webhook --event put &&
mc event add local/equipments-manuals arn:minio:sqs::ingest:webhook --event delete &&
mc event list local/equipments-manuals
"

That’s it. Nothing else.

This is all you need most days to run application:
docker compose up -d
docker compose up -d --build fastapi
docker compose logs -f fastapi


# FieldAssist – MinIO → FastAPI → Ingestion Runbook

## Architecture (source of truth)

MinIO
  └─ Bucket events (ObjectCreated / ObjectRemoved)
      └─ Webhook (http://fastapi:8000/ingest/minio-event)
          └─ FastAPI
              ├─ Postgres (metadata + event tracking)
              └─ Qdrant (vectors)

MinIO bucket notifications are **automatically attached** at startup
by the `minio-init` service.

---

## Daily commands (SAFE)

### Start system
docker compose up -d

### Rebuild backend only
docker compose up -d --build fastapi

### Restart backend
docker compose restart fastapi

### Watch ingestion
docker compose logs -f fastapi

### Check MinIO events (read-only)
docker compose run --rm minio-init sh -lc \
"mc event list local/equipments-manuals"

---

## Commands to AVOID

❌ docker compose down -v  
❌ docker volume prune  
❌ deleting MinIO bucket manually  
❌ docker rm -f minio container  

These remove:
- uploaded documents
- bucket notifications
- ingestion state

---

## When manual intervention is needed (RARE)

You ONLY need manual commands if:
- MinIO volume was deleted
- Bucket name was changed
- Webhook config changed
- You intentionally reset storage

### Recovery command
docker compose run --rm minio-init

This:
- recreates bucket
- reattaches webhook
- restores events

---

## Expected healthy behavior

Upload file →
- MinIO sends webhook
- FastAPI logs: "MinIO webhook endpoint hit"
- Ingestion pipeline runs
- Vectors stored in Qdrant
- Metadata written to Postgres

Delete file →
- Metadata removed
- Vectors removed