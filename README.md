
---

## 📂 Project Folder Structure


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
│
├── retrieval/
│ ├── retriever.py # Dense retrieval from Qdrant
│ └── reranker.py # Optional cross-encoder reranking
│
├── rag/
│ └── rag_chain.py # End-to-end RAG pipeline
│ └── citation_formatter.py
  └── pdf_highlighter.py
  └── section_title.py
├── embeddings/
│ └── hf_embeddings.py # HuggingFace embeddings (CPU)
│ 

├── vectorstore/
│ └── qdrant_client.py # Qdrant connection & operations
│
├── metadata/
│ └── postgres.py # Chunk metadata persistence
│
├── config.py # Centralized configuration
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── README.md
├── .env
└── .gitignore
└── .dockerignore