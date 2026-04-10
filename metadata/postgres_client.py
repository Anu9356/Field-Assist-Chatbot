# metadata/postgres_client.py

# Re-export from schema
from .schema import (
    init_metadata_table,
    init_event_tables,
    init_extended_schema,
    init_field_assist_schema,
    init_historical_jobs_table,
    init_parts_schema,
    init_discrepancy_table,
    init_notifications_table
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
    list_active_sessions,
    list_user_sessions,
    list_guest_sessions,
    delete_chat_session,
    search_chat_messages,
    update_chat_title,
    get_chat_session_status,
    update_chat_session_status,
)

# Re-export from bookmarks
from .bookmarks import (
    create_bookmark,
    list_bookmarks,
    delete_bookmark,
)

# Re-export from users
from .users import (
    init_user_table,
    create_user,
    get_user_by_email,
    get_user_by_id
)

# Re-export from discrepancies
from .discrepancies import (
    create_discrepancy,
    list_discrepancies,
    get_discrepancy_by_id,
    update_discrepancy_status
)

# Re-export from notifications
from .notifications import (
    create_notification,
    list_notifications,
    mark_notification_read
)


# Re-export from diagram_store (EPIC-04)
from .diagram_store import (
    init_diagram_index,
    upsert_diagram_page,
    search_diagram_pages,
    get_all_diagram_pages_for_document,
)

from .upsert_work_orders import (
    upsert_work_orders,
)
