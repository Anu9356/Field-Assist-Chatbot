from api.logger import get_logger
from .db import _conn
from metadata.diagram_store import init_diagram_index

logger = get_logger("metadata.schema")

def init_metadata_table():
    ddl_create = """
    CREATE TABLE IF NOT EXISTS chunk_metadata (
        content_hash TEXT PRIMARY KEY,
        document_id TEXT, document_name TEXT, bucket TEXT, object_key TEXT,
        total_pages INT, page_number INT, chunk_length_chars INT, domain TEXT,
        section_title TEXT, vector_version TEXT, chunk_text TEXT
    );
    """
    ddl_alter = """
    ALTER TABLE chunk_metadata ADD COLUMN IF NOT EXISTS document_id TEXT;
    ALTER TABLE chunk_metadata ADD COLUMN IF NOT EXISTS total_pages INT;
    ALTER TABLE chunk_metadata ADD COLUMN IF NOT EXISTS domain TEXT;
    """
    ddl_indexes = """
    CREATE INDEX IF NOT EXISTS idx_chunk_metadata_document_id ON chunk_metadata(document_id);
    CREATE INDEX IF NOT EXISTS idx_chunk_metadata_document_name ON chunk_metadata(document_name);
    CREATE INDEX IF NOT EXISTS idx_chunk_metadata_object_key ON chunk_metadata(object_key);
    CREATE INDEX IF NOT EXISTS idx_chunk_metadata_chunk_text_fts ON chunk_metadata USING GIN (to_tsvector('english', chunk_text));
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_create)
            cur.execute(ddl_alter)
            cur.execute(ddl_indexes)
    logger.info("chunk_metadata ensured (schema + indexes)")


def init_event_tables():
    ddl_events = """
    CREATE TABLE IF NOT EXISTS ingestion_events (
        event_id TEXT PRIMARY KEY, bucket TEXT, object_key TEXT, etag TEXT,
        status TEXT, error TEXT, payload_json TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW(), updated_at TIMESTAMPTZ DEFAULT NOW()
    );
    """
    ddl_dlq = """
    CREATE TABLE IF NOT EXISTS ingestion_dead_letter (
        id SERIAL PRIMARY KEY, event_id TEXT, bucket TEXT, object_key TEXT, etag TEXT,
        error TEXT, payload_json TEXT, created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_events)
            cur.execute(ddl_dlq)
    logger.info("event tables ensured")


def init_extended_schema():
    ddl_documents = """
    CREATE TABLE IF NOT EXISTS documents (
        document_id TEXT PRIMARY KEY, document_name TEXT, bucket TEXT, object_key TEXT,
        etag TEXT, domain TEXT, created_at TIMESTAMPTZ DEFAULT NOW(), updated_at TIMESTAMPTZ DEFAULT NOW()
    );
    """
    ddl_alter_chunk = """
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='chunk_metadata' AND column_name='document_type') THEN
            ALTER TABLE chunk_metadata DROP COLUMN document_type;
        END IF;
    END$$;
    ALTER TABLE chunk_metadata ADD COLUMN IF NOT EXISTS domain TEXT;
    """
    ddl_equipment = """
    CREATE TABLE IF NOT EXISTS equipment (
        equipment_id SERIAL PRIMARY KEY, equipment_name TEXT UNIQUE NOT NULL, created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """
    ddl_document_equipment = """
    CREATE TABLE IF NOT EXISTS document_equipment (
        document_id TEXT NOT NULL, equipment_id INT NOT NULL, created_at TIMESTAMPTZ DEFAULT NOW(),
        PRIMARY KEY (document_id, equipment_id),
        FOREIGN KEY (document_id) REFERENCES documents(document_id) ON DELETE CASCADE,
        FOREIGN KEY (equipment_id) REFERENCES equipment(equipment_id) ON DELETE CASCADE
    );
    """
    ddl_equipment_indexes = """
    CREATE INDEX IF NOT EXISTS idx_equipment_name ON equipment(equipment_name);
    CREATE INDEX IF NOT EXISTS idx_document_equipment_doc ON document_equipment(document_id);
    CREATE INDEX IF NOT EXISTS idx_document_equipment_eq ON document_equipment(equipment_id);
    """
    ddl_document_relationships = """
    CREATE TABLE IF NOT EXISTS document_relationships (
        id SERIAL PRIMARY KEY, source_document_id TEXT NOT NULL, target_document_id TEXT NOT NULL,
        relationship_type TEXT NOT NULL, equipment_id INT NOT NULL, created_at TIMESTAMPTZ DEFAULT NOW(),
        UNIQUE(source_document_id, target_document_id, relationship_type, equipment_id),
        FOREIGN KEY (source_document_id) REFERENCES documents(document_id) ON DELETE CASCADE,
        FOREIGN KEY (target_document_id) REFERENCES documents(document_id) ON DELETE CASCADE,
        FOREIGN KEY (equipment_id) REFERENCES equipment(equipment_id) ON DELETE CASCADE
    );
    """
    ddl_chat_sessions = """
    CREATE TABLE IF NOT EXISTS chat_sessions (
    id UUID PRIMARY KEY,
    user_id TEXT,
    title TEXT,
    summary TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    expires_at TIMESTAMPTZ,
    work_order_id TEXT NULL
);
    """
    ddl_chat_sessions_context = """
ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS context TEXT;
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='chat_sessions' AND column_name='user_id') THEN
            ALTER TABLE chat_sessions ADD COLUMN user_id INTEGER;
        END IF;
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='chat_sessions' AND column_name='guest_id') THEN
            ALTER TABLE chat_sessions ADD COLUMN guest_id TEXT;
        END IF;
    END$$;
"""
    ddl_chat_messages = """
    CREATE TABLE IF NOT EXISTS chat_messages (
    id UUID PRIMARY KEY,
    session_id UUID REFERENCES chat_sessions(id) ON DELETE CASCADE,
    role TEXT CHECK (role IN ('user','assistant')),
    content TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
    """
    ddl_bookmarks = """
    CREATE TABLE IF NOT EXISTS bookmarks (
        id UUID PRIMARY KEY,
        session_id UUID REFERENCES chat_sessions(id) ON DELETE CASCADE,
        message_id UUID REFERENCES chat_messages(id) ON DELETE CASCADE,
        user_id INTEGER,
        guest_id TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """
    
    ddl_work_orders = """
    -- Create a sequence for incremental numbers
    CREATE SEQUENCE IF NOT EXISTS work_order_seq START 1001;

    -- Create table
    CREATE TABLE IF NOT EXISTS work_orders (
        work_order_id TEXT PRIMARY KEY DEFAULT ('WO-' || nextval('work_order_seq')),
        location TEXT,
        tasks TEXT,
        scope TEXT,
        equipment_ids TEXT[],
        user_id TEXT NULL,
        document_name TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """

    ddl_chat_indexes = """
    CREATE INDEX IF NOT EXISTS idx_chat_sessions_updated ON chat_sessions(updated_at DESC);
    CREATE INDEX IF NOT EXISTS idx_chat_messages_session ON chat_messages(session_id);
    CREATE INDEX IF NOT EXISTS idx_chat_messages_content_fts ON chat_messages USING GIN (to_tsvector('english', content));
    CREATE INDEX IF NOT EXISTS idx_bookmarks_user ON bookmarks(user_id);
    CREATE INDEX IF NOT EXISTS idx_bookmarks_guest ON bookmarks(guest_id);
    CREATE INDEX IF NOT EXISTS idx_bookmarks_session ON bookmarks(session_id);
    CREATE INDEX IF NOT EXISTS idx_chat_sessions_user
    ON chat_sessions(user_id);
    CREATE INDEX IF NOT EXISTS idx_chat_messages_session_time
    ON chat_messages(session_id, created_at);
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_documents)
            cur.execute(ddl_work_orders)
            cur.execute(ddl_alter_chunk)
            cur.execute(ddl_equipment)
            cur.execute(ddl_document_equipment)
            cur.execute(ddl_equipment_indexes)
            cur.execute(ddl_document_relationships)
            cur.execute(ddl_chat_sessions)
            cur.execute(ddl_chat_messages)
            cur.execute(ddl_bookmarks)
            cur.execute(ddl_chat_indexes)
            cur.execute(ddl_chat_sessions_context)
    logger.info("extended document schema ensured")

def init_historical_jobs_table():
    ddl_jobs = """
    CREATE TABLE IF NOT EXISTS historical_jobs (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        job_id TEXT NOT NULL,
        equipment_id TEXT NOT NULL,
        model_number TEXT,
        job_type TEXT,
        job_date TIMESTAMPTZ,
        technician_name TEXT,
        technician_email TEXT,
        issues_encountered TEXT,
        resolution_summary TEXT,
        technician_notes TEXT,
        outcome TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """

    ddl_indexes = """
    CREATE INDEX IF NOT EXISTS idx_hist_jobs_equipment
    ON historical_jobs(equipment_id);

    CREATE INDEX IF NOT EXISTS idx_hist_jobs_model
    ON historical_jobs(model_number);

    CREATE INDEX IF NOT EXISTS idx_hist_jobs_job_type
    ON historical_jobs(job_type);

    CREATE INDEX IF NOT EXISTS idx_hist_jobs_date
    ON historical_jobs(job_date DESC);
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_jobs)
            cur.execute(ddl_indexes)

    logger.info("historical_jobs table ensured")
