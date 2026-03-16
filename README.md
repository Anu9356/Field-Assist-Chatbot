
---

## 📂 Project Folder Structure

field-assist/
+-- api/
|  +-- main.py # FastAPI app & routes
|  +-- logger.py # Central logging
|  +-- auth_routes.py # Auth endpoints
+-- auth/
|  +-- __init__.py
|  +-- auth_models.py
|  +-- dependencies.py
|  +-- jwt_handler.py
|  +-- password.py
+-- embeddings/
|  +-- hf_embeddings.py # HuggingFace embeddings (CPU)
+-- ingestion/
|  +-- chunker.py
|  +-- docx_loader.py
|  +-- domain_classifier.py # Domain tagging (POC-safe)
|  +-- domain_schema.py
|  +-- equipment_linker.py
|  +-- image_loader.py
|  +-- ingestion_pipeline.py # Load -> chunk -> embed -> store
|  +-- loader_factory.py # Document loaders (PDF, DOCX, etc.)
|  +-- metadata_enricher.py
|  +-- minio_client.py # MinIO download & utilities
|  +-- pdf_loader.py
|  +-- relationship_builder.py
|  +-- txt_loader.py
|  +-- xlsx_loader.py
+-- integration/
|  +-- n8n_client.py
+-- llm/
|  +-- grok_client.py
+-- metadata/
|  +-- __init__.py
|  +-- db.py                 # Connection pooling & context manager
|  +-- schema.py             # DDL / Table initializations
|  +-- chunks.py             # Vector/chunk metadata CRUD
|  +-- documents.py          # Document relationships & cascade deletes
|  +-- events.py             # MinIO webhook event idempotency & DLQ
|  +-- search.py             # Keyword search & ILIKE fallback
|  +-- chat.py               # Chat session & message history
|  +-- bookmarks.py          # Chat answer bookmarks
|  +-- users.py              # User accounts & auth helpers
|  +-- postgres_client.py    # FACADE: Exports everything so existing imports don't break
+-- rag/
|  +-- rag_chain.py # End-to-end RAG pipeline
|  +-- citation_formatter.py
|  +-- pdf_highlighter.py
|  +-- section_title.py
|  +-- conflict_detector.py
|  +-- conflict_presenter.py
|  +-- query_intent.py
|  +-- conflict_resolver.py
+-- retrieval/
|  +-- retriever.py # Dense retrieval from Qdrant
|  +-- reranker.py # Optional cross-encoder reranking
+-- UI/
|  +-- public/                         # Static assets (icons, logos)
|  +-- src/                            # Main source code
|  |  +-- assets/                      # Images and styles used in the app
|  |  |  +-- react.svg                 # React logo asset
|  |  +-- components/                  # Shared presentation components
|  |  |  +-- ui/                        # Generic UI primitives
|  |  |  |  +-- toast/                  # Toast notification component
|  |  |  |  |  +-- toast.module.css     # Toast styles
|  |  |  |  |  +-- toast.tsx            # Toast logic and JSX
|  |  +-- context/                     # React context providers
|  |  |  +-- auth_context.tsx          # Authentication state and logic
|  |  |  +-- chat_context.tsx          # Chat state (messages, sessions)
|  |  |  +-- theme_context.tsx         # UI theme (light/dark mode)
|  |  |  +-- voice_context.tsx         # Voice interaction state
|  |  +-- features/                    # Feature-specific logic and UI
|  |  |  +-- chat_components/          # AI Chat interface components
|  |  |  |  +-- chat_header/            # Top bar for chat
|  |  |  |  |  +-- chat_header.module.css
|  |  |  |  |  +-- chat_header.tsx
|  |  |  |  +-- chat_input_area/        # Message input and controls
|  |  |  |  |  +-- chat_input_area.module.css
|  |  |  |  |  +-- chat_input_area.tsx
|  |  |  |  +-- chat_sidebar/           # History and session management
|  |  |  |  |  +-- chat_sidebar.module.css
|  |  |  |  |  +-- chat_sidebar.tsx
|  |  |  |  +-- citation_inline/        # In-text reference links
|  |  |  |  |  +-- citation_inline.module.css
|  |  |  |  |  +-- citation_inline.tsx
|  |  |  |  +-- clarification_chips/    # Quick response/shorthand buttons
|  |  |  |  |  +-- clarification_chips.module.css
|  |  |  |  |  +-- clarification_chips.tsx
|  |  |  |  +-- code_block/             # Syntax highlighted code display
|  |  |  |  |  +-- code_block.module.css
|  |  |  |  |  +-- code_block.tsx
|  |  |  |  +-- feedback_modal/         # User feedback collection
|  |  |  |  |  +-- feedback_modal.module.css
|  |  |  |  |  +-- feedback_modal.tsx
|  |  |  |  +-- message_bubble/         # Individual message display
|  |  |  |  |  +-- message_bubble.module.css
|  |  |  |  |  +-- message_bubble.tsx
|  |  |  |  +-- source_viewer/          # Detailed citation/document view
|  |  |  |  |  +-- source_viewer.module.css
|  |  |  |  |  +-- source_viewer.tsx
|  |  |  |  +-- thinking_bubble/        # AI processing state indicator
|  |  |  |  |  +-- thinking_bubble.module.css
|  |  |  |  |  +-- thinking_bubble.tsx
|  |  |  +-- dashboard_components/      # Admin and Technician dashboard
|  |  |  |  +-- document_list/           # View and manage uploaded files
|  |  |  |  |  +-- document_list.module.css
|  |  |  |  |  +-- document_list.tsx
|  |  |  |  +-- file_upload_zone/        # Drag-and-drop file ingestion
|  |  |  |  |  +-- file_upload_zone.module.css
|  |  |  |  |  +-- file_upload_zone.tsx
|  |  |  |  +-- metadata_modal/          # Edit document metadata
|  |  |  |  |  +-- metadata.tsx
|  |  |  |  |  +-- metadata_modal.module.css
|  |  |  +-- voice_components/          # Voice control features
|  |  |  |  +-- mic_test_modal/          # Audio input calibration
|  |  |  |  |  +-- mic_test_modal.module.css
|  |  |  |  |  +-- mic_test_modal.tsx
|  |  |  |  +-- voice_help_modal/        # Instructions for voice commands
|  |  |  |  |  +-- voice_help_modal.module.css
|  |  |  |  |  +-- voice_help_modal.tsx
|  |  |  |  +-- voice_status_banners/    # Visual feedback for voice activity
|  |  |  |  |  +-- voice_status_banners.module.css
|  |  |  |  |  +-- voice_status_banners.tsx
|  |  +-- pages/                        # Top-level route components
|  |  |  +-- admin_dashboard/            # Root for admin management view
|  |  |  +-- technician_chat/            # Root for AI chat assistant view
|  |  +-- services/                     # Backend API integration
|  |  |  +-- api.tsx                     # Centralized Fetch/Axios logic
|  |  +-- types/                        # Cross-app TypeScript interfaces
|  |  |  +-- index.tsx                   # Exported domain types
|  |  +-- utils/                        # Helper functions
|  |  |  +-- voice_utils.ts              # Audio processing helpers
|  |  +-- App.tsx                        # Main router and provider wrapper
|  |  +-- index.css                      # Global CSS variables and resets
|  |  +-- main.tsx                       # DOM mounting and Vite bootstrap
|  +-- .env                              # Local environment config
|  +-- .eslintrc.cjs                     # ESLint configuration (legacy)
|  +-- eslint.config.js                  # Modern ESLint configuration
|  +-- index.html                        # HTML shell
|  +-- package.json                      # Scripts and dependencies
|  +-- vite.config.ts                    # Build tool configuration
+-- vectorstore/
|  +-- qdrant_client.py # Qdrant connection & operations
+-- config.py # Centralized configuration
+-- requirements.txt
+-- Dockerfile
+-- docker-compose.yml
+-- README.md
+-- .env
+-- .gitignore
+-- .dockerignore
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
---

## Chat UX Features (Technician UI)

The Technician chat UI supports:
- Chat session delete (sidebar trash icon)
- Answer bookmarking (bookmark icon on AI answers)
- Bookmarks tab with per-chat grouping and a total count badge in the sidebar header
- Search by keyword and date range (search tab)
- Search results grouped by chat
- Deep links that scroll to a specific message with a brief highlight
- Inline search bar in the chat view

Related frontend files:
- `UI/src/features/chat_components/chat_sidebar/chat_sidebar.tsx`
- `UI/src/features/chat_components/message_bubble/message_bubble.tsx`
- `UI/src/pages/technician_chat/technician_chat.tsx`

Related backend endpoints:
- `DELETE /chat/{session_id}`
- `POST /chat/{session_id}/bookmark`
- `GET /chat/bookmarks`
- `DELETE /chat/bookmarks/{bookmark_id}`
- `GET /chat/search?query=&start_date=&end_date=`






