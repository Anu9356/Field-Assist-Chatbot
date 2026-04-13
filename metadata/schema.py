from api.logger import get_logger
from .db import _conn
from metadata.diagram_store import init_diagram_index

logger = get_logger("metadata.schema")

def init_metadata_table():
    """Create or migrate chunk_metadata table and indexes."""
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
    """Create ingestion_events and dead-letter tables."""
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
    """Create extended document/chat schema tables and indexes."""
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
    user_id INTEGER,
    title TEXT,
    summary TEXT,
    work_order_id TEXT NULL,
    status TEXT DEFAULT 'open',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    expires_at TIMESTAMPTZ
);
    ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS work_order_id TEXT;
    ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS status TEXT;
    """
    ddl_chat_sessions_context = """
ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS context TEXT;
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='chat_sessions' AND column_name='user_id') THEN
            ALTER TABLE chat_sessions ADD COLUMN user_id INTEGER;
        END IF;
        IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='chat_sessions' AND column_name='user_id' AND data_type='text') THEN
            ALTER TABLE chat_sessions ALTER COLUMN user_id TYPE INTEGER USING NULLIF(user_id, '')::integer;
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

"""
PASTE THIS FUNCTION into your existing metadata/schema.py file.
Call it from your app startup alongside the other init_* functions.

It creates all 10 Field Assist tables in FK-safe order.
Fully idempotent — safe to call on every startup.

NOTE: named equipment_assets (not equipment) to avoid clashing
      with the existing RAG 'equipment' table.
      work_orders.assignee_id → users.id  (no separate technicians table)
"""

def init_field_assist_schema():
    """Create all Field Assist tables in FK-safe order (idempotent)."""
    ddl_locations = """
    CREATE TABLE IF NOT EXISTS locations (
        location_id  TEXT PRIMARY KEY,
        name         TEXT NOT NULL,
        address      TEXT,
        region       TEXT,
        created_at   TIMESTAMPTZ DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_locations_region ON locations(region);
    """

    ddl_equipment_assets = """
    CREATE TABLE IF NOT EXISTS equipment_assets (
        equipment_id    TEXT PRIMARY KEY,
        equipment_name  TEXT NOT NULL,
        equipment_type  TEXT NOT NULL,
        manufacturer    TEXT,
        model           TEXT,
        voltage_rating  TEXT,
        location_id     TEXT NOT NULL REFERENCES locations(location_id) ON DELETE RESTRICT,
        install_date    DATE,
        created_at      TIMESTAMPTZ DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_equipment_assets_location ON equipment_assets(location_id);
    CREATE INDEX IF NOT EXISTS idx_equipment_assets_type     ON equipment_assets(equipment_type);
    """

    ddl_work_order_types = """
    CREATE TABLE IF NOT EXISTS work_order_types (
        type_code  TEXT PRIMARY KEY,
        type_name  TEXT NOT NULL
    );
    INSERT INTO work_order_types (type_code, type_name) VALUES
        ('MAINT', 'Maintenance'),
        ('INSP',  'Inspection'),
        ('TEST',  'Testing'),
        ('REPR',  'Repair'),
        ('EMRG',  'Emergency')
    ON CONFLICT (type_code) DO NOTHING;
    """

    # NULL applies_to_location_id = default for all sites
    # Non-NULL                    = location-specific override (e.g. bushfire zone)
    ddl_procedure_templates = """
    CREATE TABLE IF NOT EXISTS procedure_templates (
        procedure_id            TEXT PRIMARY KEY,
        title                   TEXT NOT NULL,
        work_type               TEXT NOT NULL REFERENCES work_order_types(type_code),
        equipment_type          TEXT NOT NULL,
        version                 INT  NOT NULL DEFAULT 1,
        description             TEXT,
        created_at              TIMESTAMPTZ DEFAULT NOW(),
        updated_at              TIMESTAMPTZ DEFAULT NOW()
    );
    -- Add location override column if this table pre-existed without it
    ALTER TABLE procedure_templates
        ADD COLUMN IF NOT EXISTS applies_to_location_id
        TEXT REFERENCES locations(location_id) ON DELETE SET NULL;
    CREATE INDEX IF NOT EXISTS idx_proc_tmpl_equipment_type ON procedure_templates(equipment_type);
    CREATE INDEX IF NOT EXISTS idx_proc_tmpl_work_type      ON procedure_templates(work_type);
    CREATE INDEX IF NOT EXISTS idx_proc_tmpl_location       ON procedure_templates(applies_to_location_id);
    """

    ddl_procedure_steps = """
    CREATE TABLE IF NOT EXISTS procedure_steps (
        id                   SERIAL PRIMARY KEY,
        procedure_id         TEXT NOT NULL REFERENCES procedure_templates(procedure_id) ON DELETE CASCADE,
        step_number          INT  NOT NULL,
        step_desc            TEXT NOT NULL,
        acceptance_criteria  TEXT,
        created_at           TIMESTAMPTZ DEFAULT NOW(),
        UNIQUE (procedure_id, step_number)
    );
    CREATE INDEX IF NOT EXISTS idx_proc_steps_procedure ON procedure_steps(procedure_id);
    """

    ddl_procedure_tools = """
    CREATE TABLE IF NOT EXISTS procedure_tools (
        id            SERIAL PRIMARY KEY,
        procedure_id  TEXT NOT NULL REFERENCES procedure_templates(procedure_id) ON DELETE CASCADE,
        tool_name     TEXT NOT NULL,
        quantity      INT  NOT NULL DEFAULT 1,
        created_at    TIMESTAMPTZ DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_proc_tools_procedure ON procedure_tools(procedure_id);
    """

    ddl_procedure_ppe = """
    CREATE TABLE IF NOT EXISTS procedure_ppe (
        id            SERIAL PRIMARY KEY,
        procedure_id  TEXT NOT NULL REFERENCES procedure_templates(procedure_id) ON DELETE CASCADE,
        ppe_item      TEXT NOT NULL,
        created_at    TIMESTAMPTZ DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_proc_ppe_procedure ON procedure_ppe(procedure_id);
    """

    ddl_inventory = """
    CREATE TABLE IF NOT EXISTS inventory (
        item_id             TEXT PRIMARY KEY,
        item_name           TEXT         NOT NULL,
        category            TEXT,
        unit                TEXT,
        qty_in_stock        INT          NOT NULL DEFAULT 0,
        min_stock_level     INT          NOT NULL DEFAULT 0,
        warehouse_location  TEXT,
        bin_number          TEXT,
        supplier            TEXT,
        unit_cost_aud       NUMERIC(10,2),
        created_at          TIMESTAMPTZ DEFAULT NOW(),
        updated_at          TIMESTAMPTZ DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_inventory_category ON inventory(category);
    """

    ddl_procedure_materials = """
    CREATE TABLE IF NOT EXISTS procedure_materials (
        id            SERIAL PRIMARY KEY,
        procedure_id  TEXT NOT NULL REFERENCES procedure_templates(procedure_id) ON DELETE CASCADE,
        item_id       TEXT NOT NULL REFERENCES inventory(item_id)               ON DELETE RESTRICT,
        qty_required  INT  NOT NULL DEFAULT 1,
        notes         TEXT,
        created_at    TIMESTAMPTZ DEFAULT NOW(),
        UNIQUE (procedure_id, item_id)
    );
    CREATE INDEX IF NOT EXISTS idx_proc_materials_procedure ON procedure_materials(procedure_id);
    CREATE INDEX IF NOT EXISTS idx_proc_materials_item      ON procedure_materials(item_id);
    """

    # assignee_id → users.id  (existing users table serves as technicians)
    ddl_work_orders = """
    CREATE TABLE IF NOT EXISTS work_orders (
        work_order_id   TEXT PRIMARY KEY,
        title           TEXT NOT NULL,
        work_type       TEXT NOT NULL REFERENCES work_order_types(type_code),
        status          TEXT NOT NULL DEFAULT 'Open'
                            CHECK (status IN ('Open','In Progress','Completed','Cancelled','Escalated')),
        priority        TEXT NOT NULL DEFAULT 'Normal'
                            CHECK (priority IN ('Low','Normal','High','Critical')),
        location_id     TEXT NOT NULL REFERENCES locations(location_id)           ON DELETE RESTRICT,
        equipment_id    TEXT NOT NULL REFERENCES equipment_assets(equipment_id)   ON DELETE RESTRICT,
        procedure_id    TEXT NOT NULL REFERENCES procedure_templates(procedure_id) ON DELETE RESTRICT,
        assignee_id     INT  REFERENCES users(id)                                 ON DELETE SET NULL,
        scheduled_date  DATE,
        estimated_hrs   NUMERIC(5,2),
        special_notes   TEXT,
        created_at      TIMESTAMPTZ DEFAULT NOW(),
        updated_at      TIMESTAMPTZ DEFAULT NOW()
    );
    -- If table existed from a prior schema, add missing columns safely.
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS title          TEXT;
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS work_type      TEXT;
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS status         TEXT;
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS priority       TEXT;
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS location_id    TEXT;
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS equipment_id   TEXT;
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS procedure_id   TEXT;
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS assignee_id    INT;
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS scheduled_date DATE;
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS estimated_hrs  NUMERIC(5,2);
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS special_notes  TEXT;
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS created_at     TIMESTAMPTZ;
    ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS updated_at     TIMESTAMPTZ;
    CREATE INDEX IF NOT EXISTS idx_wo_location   ON work_orders(location_id);
    CREATE INDEX IF NOT EXISTS idx_wo_equipment  ON work_orders(equipment_id);
    CREATE INDEX IF NOT EXISTS idx_wo_procedure  ON work_orders(procedure_id);
    CREATE INDEX IF NOT EXISTS idx_wo_assignee   ON work_orders(assignee_id);
    CREATE INDEX IF NOT EXISTS idx_wo_status     ON work_orders(status);
    CREATE INDEX IF NOT EXISTS idx_wo_sched_date ON work_orders(scheduled_date);
    """
    ddl_work_orders_alter = """
    DO $$
    BEGIN
        IF EXISTS (
            SELECT 1
            FROM pg_constraint
            WHERE conname = 'work_orders_status_check'
        ) THEN
            ALTER TABLE work_orders DROP CONSTRAINT work_orders_status_check;
        END IF;
        ALTER TABLE work_orders
            ADD CONSTRAINT work_orders_status_check
            CHECK (status IN ('Open','In Progress','Completed','Cancelled','Escalated'));
    EXCEPTION WHEN undefined_table THEN
        NULL;
    END$$;
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_locations)
            cur.execute(ddl_equipment_assets)
            cur.execute(ddl_work_order_types)
            cur.execute(ddl_procedure_templates)
            cur.execute(ddl_procedure_steps)
            cur.execute(ddl_procedure_tools)
            cur.execute(ddl_procedure_ppe)
            cur.execute(ddl_inventory)
            cur.execute(ddl_procedure_materials)
            cur.execute(ddl_work_orders)
            cur.execute(ddl_work_orders_alter)
        conn.commit()
    logger.info("field_assist tables ensured")

def init_historical_jobs_table():
    """Create historical_jobs table and supporting indexes."""
    ddl_jobs = """
    CREATE TABLE IF NOT EXISTS historical_jobs (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        work_order_id TEXT NOT NULL,
        equipment_id TEXT NOT NULL,
        model_number TEXT,
        work_type TEXT,
        job_date TIMESTAMPTZ,
        issues_encountered TEXT,
        resolution_summary TEXT,
        user_notes TEXT,
        outcome TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """
    ddl_alter = """
    ALTER TABLE historical_jobs ADD COLUMN IF NOT EXISTS work_type TEXT;
    ALTER TABLE historical_jobs ADD COLUMN IF NOT EXISTS job_type TEXT;
    """

    ddl_indexes = """
    CREATE INDEX IF NOT EXISTS idx_hist_jobs_equipment
    ON historical_jobs(equipment_id);

    CREATE INDEX IF NOT EXISTS idx_hist_jobs_model
    ON historical_jobs(model_number);

    CREATE INDEX IF NOT EXISTS idx_hist_jobs_job_type
    ON historical_jobs(work_type);

    CREATE INDEX IF NOT EXISTS idx_hist_jobs_date
    ON historical_jobs(job_date DESC);
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_jobs)
            cur.execute(ddl_alter)
            cur.execute(ddl_indexes)

    logger.info("historical_jobs table ensured")

def init_parts_schema():
    """Add parts-related columns and indexes to inventory."""
    ddl_alter_inventory = """
    ALTER TABLE inventory ADD COLUMN IF NOT EXISTS part_number                TEXT UNIQUE;
    ALTER TABLE inventory ADD COLUMN IF NOT EXISTS description                TEXT;
    ALTER TABLE inventory ADD COLUMN IF NOT EXISTS specifications             JSONB;
    ALTER TABLE inventory ADD COLUMN IF NOT EXISTS warehouse_address          TEXT;
    ALTER TABLE inventory ADD COLUMN IF NOT EXISTS compatible_equipment_ids   TEXT[];
    """

    ddl_indexes = """
    CREATE INDEX IF NOT EXISTS idx_inventory_part_number
        ON inventory(part_number);
    CREATE INDEX IF NOT EXISTS idx_inventory_desc_fts
        ON inventory USING GIN (to_tsvector('english', description));
    """

    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_alter_inventory)
            cur.execute(ddl_indexes)
        conn.commit()
    logger.info("inventory parts columns ensured")

def init_discrepancy_table():
    """Create field_discrepancies table and indexes."""
    ddl_discrepancy = """
    CREATE TABLE IF NOT EXISTS field_discrepancies (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        session_id UUID REFERENCES chat_sessions(id) ON DELETE SET NULL,
        work_order_id TEXT,
        technician_id INT REFERENCES users(id) ON DELETE SET NULL,
        description TEXT NOT NULL,
        reality_details TEXT,
        plan_details TEXT,
        status TEXT DEFAULT 'Open' CHECK (status IN ('Open', 'Escalated', 'Resolved')),
        priority TEXT DEFAULT 'Normal' CHECK (priority IN ('Low', 'Normal', 'High', 'Critical')),
        resolution_guidance TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW()
    );
    ALTER TABLE field_discrepancies DROP CONSTRAINT IF EXISTS field_discrepancies_work_order_id_fkey;
    """
    ddl_indexes = """
    CREATE INDEX IF NOT EXISTS idx_field_discrepancies_session ON field_discrepancies(session_id);
    CREATE INDEX IF NOT EXISTS idx_field_discrepancies_work_order ON field_discrepancies(work_order_id);
    CREATE INDEX IF NOT EXISTS idx_field_discrepancies_status ON field_discrepancies(status);
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_discrepancy)
            cur.execute(ddl_indexes)
        conn.commit()
    logger.info("field_discrepancies table ensured")

def init_notifications_table():
    """Create notifications table and indexes."""
    ddl_notifications = """
    CREATE TABLE IF NOT EXISTS notifications (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        recipient_id INT REFERENCES users(id) ON DELETE CASCADE,
        recipient_role TEXT,
        message TEXT NOT NULL,
        discrepancy_id UUID REFERENCES field_discrepancies(id) ON DELETE CASCADE,
        is_read BOOLEAN DEFAULT FALSE,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW()
    );
    """
    ddl_indexes = """
    CREATE INDEX IF NOT EXISTS idx_notifications_recipient ON notifications(recipient_id);
    CREATE INDEX IF NOT EXISTS idx_notifications_role ON notifications(recipient_role);
    CREATE INDEX IF NOT EXISTS idx_notifications_read ON notifications(is_read);
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl_notifications)
            cur.execute(ddl_indexes)
        conn.commit()
    logger.info("notifications table ensured")
