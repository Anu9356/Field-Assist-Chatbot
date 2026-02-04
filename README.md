rag-fieldassist/
│
├── api/
    └── __init__.py
│   └── main.py
│
├── ingestion/
    └── __init__.py
│   ├── ingestion_pipeline.py
│   ├── loader_factory.py
│   ├── pdf_loader.py
│   ├── image_loader.py
│   ├── chunker.py
│   └── metadata_enricher.py
│
├── embeddings/
│   └── hf_embeddings.py
│
├── vectorstore/
    └── __init__.py
│   └── qdrant_client.py
│
├── metadata/
    └── __init__.py
│   └── postgres_client.py
│
├── retrieval/
    └── __init__.py
│   ├── retriever.py
│   └── reranker.py
│
├── rag/
    └── __init__.py
│   └── rag_chain.py
    └── citation_formatter.py
│
├── llm/
    └── __init__.py
│   └── grok_client.py
│
├── config.py
├── requirements.txt
└── README.md
