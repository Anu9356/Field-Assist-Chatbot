import React, { useState } from 'react';
import { Plus, MessageSquare, Trash2, Search, Bookmark as BookmarkIcon, X, Pencil, Check } from 'lucide-react';
import { use_chat } from '../../../context/chat_context';
import type { SearchResult } from '../../../types/index';
import clsx from 'clsx';
import styles from './chat_sidebar.module.css';

interface SidebarProps {
  is_mobile_open: boolean;
  on_close: () => void;
}

export const ChatSidebar: React.FC<SidebarProps> = ({ is_mobile_open, on_close }) => {
  const { 
    sessions, 
    current_session_id, 
    create_new_session, 
    switch_session,
    delete_session,
    search_history,
    clear_search,
    search_results,
    is_searching,
    bookmarks,
    open_message,
    clear_all_bookmarks,
    rename_session
  } = use_chat();

  const [query, setQuery] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [hasSearched, setHasSearched] = useState(false);
  const [activeTab, setActiveTab] = useState<'recent' | 'bookmarks' | 'search'>('recent');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');

  const groupedResults = search_results.reduce<Record<string, SearchResult[]>>((acc, r) => {
    const key = r.session_title || r.session_id || 'Chat';
    if (!acc[key]) acc[key] = [];
    acc[key].push(r);
    return acc;
  }, {});

  const groupedBookmarks = bookmarks.reduce<Record<string, typeof bookmarks>>((acc, b) => {
    const key = b.session_title || b.session_id || 'Chat';
    if (!acc[key]) acc[key] = [];
    acc[key].push(b);
    return acc;
  }, {});

  const handle_new_chat = () => {
    create_new_session();
    if (window.innerWidth < 768) on_close(); 
  };

  const handle_switch = (id: string) => {
    switch_session(id);
    if (window.innerWidth < 768) on_close();
  };

  const handle_delete = async (id: string) => {
    if (!window.confirm("Delete this chat? This cannot be undone.")) return;
    await delete_session(id);
  };

  const start_edit = (id: string, currentTitle: string) => {
    setEditingId(id);
    setEditTitle(currentTitle || '');
  };

  const cancel_edit = () => {
    setEditingId(null);
    setEditTitle('');
  };

  const save_edit = async () => {
    if (!editingId) return;
    const title = editTitle.trim();
    if (!title) return;
    await rename_session(editingId, title);
    setEditingId(null);
  };

  const handle_search = async () => {
    const start = startDate ? new Date(startDate).toISOString() : undefined;
    const end = endDate ? new Date(endDate).toISOString() : undefined;
    setHasSearched(true);
    await search_history(query || undefined, start, end);
  };

  const handle_clear = () => {
    setQuery('');
    setStartDate('');
    setEndDate('');
    setHasSearched(false);
    clear_search();
  };

  const handle_open = (sessionId: string, messageId: string) => {
    open_message(sessionId, messageId);
    if (window.innerWidth < 768) on_close();
  };

  return (
    <>
      {/* Mobile Overlay */}
      {is_mobile_open && (
        <div className={styles.mobileOverlay} onClick={on_close} />
      )}

      {/* Sidebar Container */}
      <aside className={clsx(styles.sidebar, is_mobile_open && styles.sidebarOpen)}>
        
        {/* Header */}
        <div className={styles.header}>
          <button onClick={handle_new_chat} className={styles.newChatBtn}>
            <Plus className="w-4 h-4" />
            New Chat
          </button>
          <span className={styles.headerBadge} title="Total bookmarks">
            {bookmarks.length}
          </span>
        </div>

        {/* Tabs */}
        <div className={styles.tabRow}>
          <button
            className={clsx(styles.tabBtn, activeTab === 'recent' && styles.tabBtnActive)}
            onClick={() => setActiveTab('recent')}
          >
            Recent
          </button>
          <button
            className={clsx(styles.tabBtn, activeTab === 'bookmarks' && styles.tabBtnActive)}
            onClick={() => setActiveTab('bookmarks')}
          >
            Bookmarks <span className={styles.tabBadge}>{bookmarks.length}</span>
          </button>
          <button
            className={clsx(styles.tabBtn, activeTab === 'search' && styles.tabBtnActive)}
            onClick={() => setActiveTab('search')}
          >
            Search
          </button>
        </div>

        {/* Search */}
        {activeTab === 'search' && (
        <div className={styles.searchSection}>
          <div className={styles.searchRow}>
            <input
              className={styles.searchInput}
              placeholder="Search history..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') handle_search(); }}
            />
            <button className={styles.searchBtn} onClick={handle_search} title="Search">
              <Search className="w-4 h-4" />
            </button>
            <button className={styles.clearBtn} onClick={handle_clear} title="Clear">
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className={styles.dateRow}>
            <input
              type="date"
              className={styles.dateInput}
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
            <input
              type="date"
              className={styles.dateInput}
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </div>
        </div>
        )}

        {/* Session List */}
        <div className={styles.listContainer}>
          {activeTab === 'recent' && (
            <>
              <p className={styles.sectionTitle}>Recent</p>
          
              {sessions.map((session) => (
                <div
                  key={session.id}
                  className={clsx(
                    styles.sessionRow,
                    current_session_id === session.id && styles.sessionBtnActive
                  )}
                >
                  {editingId === session.id ? (
                    <div className={styles.editRow}>
                      <input
                        className={styles.editInput}
                        value={editTitle}
                        onChange={(e) => setEditTitle(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') save_edit();
                          if (e.key === 'Escape') cancel_edit();
                        }}
                      />
                      <button className={styles.editBtn} onClick={save_edit} title="Save">
                        <Check className="w-4 h-4" />
                      </button>
                      <button className={styles.editBtn} onClick={cancel_edit} title="Cancel">
                        <X className="w-4 h-4" />
                      </button>
                    </div>
                  ) : (
                    <>
                      <button
                        onClick={() => handle_switch(session.id)}
                        className={styles.sessionBtn}
                      >
                        <MessageSquare className="w-4 h-4 flex-shrink-0" />
                        <span className={styles.sessionTitle}>{session.title}</span>
                      </button>
                      <button
                        onClick={(e) => { e.stopPropagation(); start_edit(session.id, session.title); }}
                        className={styles.iconSmallBtn}
                        title="Edit title"
                      >
                        <Pencil className="w-4 h-4" />
                      </button>
                      <button
                        onClick={(e) => { e.stopPropagation(); handle_delete(session.id); }}
                        className={styles.deleteBtn}
                        title="Delete chat"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </>
                  )}
                </div>
              ))}
            </>
          )}

          {activeTab === 'bookmarks' && (
            <>
              <p className={styles.sectionTitle}>Bookmarks</p>
              {bookmarks.length > 0 && (
                <button
                  className={styles.clearAllBtn}
                  onClick={() => {
                    if (window.confirm("Clear all bookmarks?")) clear_all_bookmarks();
                  }}
                >
                  Clear all
                </button>
              )}
              {bookmarks.length === 0 && (
                <div className={styles.emptyState}>No bookmarks yet.</div>
              )}
              {Object.entries(groupedBookmarks).map(([title, items]) => (
                <div key={title} className={styles.groupBlock}>
                  <div className={styles.groupHeader}>
                    <span className={styles.groupTitle}>{title}</span>
                    <span className={styles.groupCount}>{items.length}</span>
                  </div>
                  {items.map((bm) => (
                    <button
                      key={bm.bookmark_id}
                      onClick={() => handle_open(bm.session_id, bm.message_id)}
                      className={styles.resultItem}
                    >
                      <BookmarkIcon className="w-4 h-4 flex-shrink-0" />
                      <span className="truncate">{bm.summary}</span>
                    </button>
                  ))}
                </div>
              ))}
            </>
          )}

          {activeTab === 'search' && (
            <>
              <p className={styles.sectionTitle}>Search Results</p>
              {is_searching && <div className={styles.emptyState}>Searching...</div>}
              {!is_searching && hasSearched && search_results.length === 0 && (
                <div className={styles.emptyState}>No results.</div>
              )}
              {Object.entries(groupedResults).map(([title, items]) => (
                <div key={title} className={styles.groupBlock}>
                  <div className={styles.groupHeader}>
                    <span className={styles.groupTitle}>{title}</span>
                    <span className={styles.groupCount}>{items.length}</span>
                  </div>
                  {items.map((r) => (
                    <button
                      key={`${r.session_id}-${r.message_id}`}
                      onClick={() => handle_open(r.session_id, r.message_id)}
                      className={styles.resultItem}
                    >
                      <Search className="w-4 h-4 flex-shrink-0" />
                      <span className="truncate">{r.summary}</span>
                    </button>
                  ))}
                </div>
              ))}
            </>
          )}
        </div>

        {/* Footer */}
        <div className={styles.footer}>
          <div className={styles.avatar}>FT</div>
          <div className={styles.userInfo}>
            <p className={styles.userName}>Field Technician</p>
            <p className={styles.userStatus}>Online</p>
          </div>
        </div>
      </aside>
    </>
  );
};
