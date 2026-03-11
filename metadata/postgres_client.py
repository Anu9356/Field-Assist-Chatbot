# metadata/postgres_client.py

# Re-export from schema
from .schema import (
    init_metadata_table,
    init_event_tables,
    init_extended_schema
)

# Re-export from chunks
from .chunks import (
    chunk_exists,
    upsert_chunk_metadata,
    fetch_metadata_by_hashes,
    get_chunk_by_vector_id,
    delete_document,
    delete_by_object_key
)

# Re-export from documents
from .documents import (
    insert_document,
    fetch_related_document_ids,
    fetch_domains_by_document_ids,
    delete_document_cascade
)

# Re-export from events
from .events import (
    event_already_done,
    mark_event_processing,
    mark_event_done,
    mark_event_failed,
    write_dead_letter,
    cleanup_old_events
)

# Re-export from search
from .search import (
    keyword_search_chunks
)

# Re-export from chat
from .chat import (
    create_chat_session,
    insert_chat_message,
    get_last_messages,
    get_full_chat_history,
    list_active_sessions
)

# Re-export from diagram_store (EPIC-04)
from .diagram_store import (
    init_diagram_index,
    upsert_diagram_page,
    search_diagram_pages,
    get_all_diagram_pages_for_document,
)