import { createContext, useContext, useState, useEffect, useRef, type ReactNode } from 'react';
import { api } from '../services/api'; 
import type { Message, ChatSession, Citation, Bookmark, SearchResult } from '../types';
import { Toast, type ToastType } from '../components/ui/toast/toast';

interface ChatContextType {
  sessions: ChatSession[];
  current_session_id: string | null;
  messages: Message[];
  bookmarks: Bookmark[];
  search_results: SearchResult[];
  is_searching: boolean;
  pending_scroll_to: string | null;
  highlighted_message_id: string | null;
  
  // Loading States
  is_thinking: boolean;
  loading_step: string;
  loading_progress: number;
  
  // Actions
  create_new_session: () => Promise<void>;
  switch_session: (id: string) => void;
  send_message: (text: string) => Promise<void>;
  cancel_request: () => void;
  submit_feedback: (msgId: string, rating: 'positive' | 'negative', reason?: string) => void;
  clear_chat: () => void;
  delete_session: (id: string) => Promise<void>;
  rename_session: (id: string, title: string) => Promise<void>;
  search_history: (query?: string, startDate?: string, endDate?: string) => Promise<void>;
  clear_search: () => void;
  open_message: (sessionId: string, messageId: string) => void;
  bookmark_message: (msg: Message) => Promise<void>;
  unbookmark_message: (msg: Message) => Promise<void>;
  refresh_bookmarks: () => Promise<void>;
  clear_pending_scroll: () => void;
  clear_highlight: () => void;
  clear_all_bookmarks: () => Promise<void>;
  refresh_sessions: () => Promise<void>;
  
  // Citations
  viewing_citation: Citation | null;
  set_viewing_citation: (citation: Citation | null) => void;
}

const ChatContext = createContext<ChatContextType | undefined>(undefined);

/**
 * *
 *  * Chat Provider functionality.
 *  * @param {{ children: ReactNode }} { children } - The { children } parameter.
 *  * @returns {any} The computed result.
 */
export const ChatProvider = ({ children }: { children: ReactNode }) => {
  // Data State
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [current_session_id, setCurrentSessionId] = useState<string | null>(null);
  const [bookmarks, setBookmarks] = useState<Bookmark[]>([]);
  const [search_results, setSearchResults] = useState<SearchResult[]>([]);
  const [is_searching, setIsSearching] = useState(false);
  const [pending_scroll_to, setPendingScrollTo] = useState<string | null>(null);
  const [highlighted_message_id, setHighlightedMessageId] = useState<string | null>(null);
  
  // UI State
  const [is_thinking, setIsThinking] = useState(false);
  const [loading_step, setLoadingStep] = useState('');
  const [loading_progress, setLoadingProgress] = useState(0);
  const [viewing_citation, set_viewing_citation] = useState<Citation | null>(null);
  const [toast, setToast] = useState<{msg: string, type: ToastType} | null>(null);

  // Refs for cancellation
  const abortControllerRef = useRef<AbortController | null>(null);

  // 1. Load History on Mount
  useEffect(() => {
    const init = async () => {
      try {
        const data = await api.getSessions();
        setSessions(data);
        if (data.length > 0) {
          setCurrentSessionId(data[0].id);
        } else {
          await create_new_session();
        }
        await refresh_bookmarks();
      } catch (err) {
        console.error("Failed to load history", err);
        await create_new_session();
      }
    };
    init();
  }, []);

  // 2. Load Messages when Session Changes
  useEffect(() => {
    if (!current_session_id) return;
    
    const loadMessages = async () => {
      try {
        const msgs = await api.getSessionMessages(current_session_id);
        setMessages(msgs);
      } catch (err) {
        console.error("Failed to load messages", err);
        setToast({ msg: "Failed to load history", type: 'error' });
      }
    };
    loadMessages();
  }, [current_session_id]);

  const create_new_session = async () => {
    try {
      const newSession = await api.createSession("New Chat");
      setSessions(prev => [newSession, ...prev]);
      setCurrentSessionId(newSession.id);
      setMessages([]);
    } catch (err) {
      console.error(err);
      setToast({ msg: "Could not create session", type: 'error' });
    }
  };

  const refresh_sessions = async () => {
    try {
      const data = await api.getSessions();
      setSessions(data);
      if (current_session_id && data.some(s => s.id === current_session_id)) {
        return;
      }
      if (data.length > 0) setCurrentSessionId(data[0].id);
    } catch (err) {
      console.error("Failed to refresh sessions", err);
    }
  };

  const switch_session = (id: string) => {
    setCurrentSessionId(id);
  };

  const cancel_request = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setIsThinking(false);
    setLoadingStep('');
    setLoadingProgress(0);
    setToast({ msg: "Request cancelled", type: 'info' });
  };

  const send_message = async (text: string) => {
    // If no session exists, create one first
    let activeSessionId = current_session_id;
    if (!activeSessionId) {
        const newSession = await api.createSession("New Chat");
        setSessions(prev => [newSession, ...prev]);
        setCurrentSessionId(newSession.id);
        activeSessionId = newSession.id;
    }

    // 1. Optimistic UI: Add user message
    const tempUserMsg: Message = {
      id: Date.now().toString(),
      role: 'user',
      content: text,
      timestamp: new Date().toISOString(),
    };
    setMessages(prev => [...prev, tempUserMsg]);
    
    // 2. Reset Loading State
    setIsThinking(true);
    setLoadingProgress(10);
    setLoadingStep("Processing request...");
    
    // Create new AbortController for this request
    abortControllerRef.current = new AbortController();

    try {
      // Simulate steps for UI effect
      const timer1 = setTimeout(() => { setLoadingStep("Searching manuals..."); setLoadingProgress(40); }, 500);
      const timer2 = setTimeout(() => { setLoadingStep("Synthesizing answer..."); setLoadingProgress(80); }, 1500);

      // 3. API CALL
      const response = await api.sendMessage(activeSessionId!, text);
      
      clearTimeout(timer1);
      clearTimeout(timer2);

      // 4. Success
      setMessages(prev => [...prev, response.message]);
      setLoadingProgress(100);

      // Reconcile server message id for bookmarking/deep links
      try {
        const serverMessages = await api.getSessionMessages(activeSessionId);
        const latestAssistant = [...serverMessages].reverse().find(m => m.role === 'ai');
        if (latestAssistant && latestAssistant.content === response.message.content) {
          setMessages(prev => {
            const idx = [...prev].reverse().findIndex(m => m.role === 'ai' && m.content === response.message.content && !m.server_id);
            if (idx === -1) return prev;
            const realIdx = prev.length - 1 - idx;
            const updated = [...prev];
            updated[realIdx] = { ...updated[realIdx], server_id: latestAssistant.server_id ?? latestAssistant.id };
            return updated;
          });
        }
      } catch (e) {
        console.warn("Failed to reconcile server message IDs", e);
      }

      // Refresh sessions to get auto-generated titles
      try {
        const updatedSessions = await api.getSessions();
        setSessions(updatedSessions);
      } catch (e) {
        console.warn("Failed to refresh sessions", e);
      }
      
      // Optional: Refresh session list to update title if backend generates one
      // const updatedSessions = await api.getSessions();
      // setSessions(updatedSessions);

    } catch (error: any) {
      if (error.name === 'AbortError') {
        // Handled in cancel_request
      } else {
        console.error(error);
        const errorMsg: Message = {
            id: Date.now().toString(),
            role: 'ai',
            content: "I'm having trouble connecting to the Knowledge Base. Please try again.",
            timestamp: new Date().toISOString(),
            is_error: true
        };
        setMessages(prev => [...prev, errorMsg]);
        setToast({ msg: "Failed to get response. Is backend running?", type: "error" });
      }
    } finally {
      setIsThinking(false);
      setLoadingStep('');
      setLoadingProgress(0);
      abortControllerRef.current = null;
    }
  };

  const submit_feedback = async (msgId: string, rating: 'positive' | 'negative', reason?: string) => {
    try {
      // Optimistic Update
      setMessages(prev => prev.map(m => m.id === msgId ? { ...m, feedback: rating } : m));
      await api.submitFeedback(msgId, rating, reason);
      setToast({ msg: "Feedback received", type: 'success' });
    } catch (err) {
      console.error(err);
      setToast({ msg: "Failed to submit feedback", type: 'error' });
    }
  };

  const clear_chat = () => {
    setMessages([]);
  };

  const delete_session = async (id: string) => {
    try {
      await api.deleteSession(id);
      setSessions(prev => {
        const remaining = prev.filter(s => s.id !== id);
        if (current_session_id === id) {
          if (remaining.length > 0) setCurrentSessionId(remaining[0].id);
          else create_new_session();
        }
        return remaining;
      });
      setToast({ msg: "Chat deleted", type: 'success' });
    } catch (err) {
      console.error(err);
      const msg = err instanceof Error ? err.message : "Failed to delete chat";
      setToast({ msg, type: 'error' });
    }
  };

  const rename_session = async (id: string, title: string) => {
    try {
      const updated = await api.updateSessionTitle(id, title);
      setSessions(prev => prev.map(s => s.id === id ? { ...s, title: updated.title } : s));
      setToast({ msg: "Chat renamed", type: 'success' });
    } catch (err) {
      console.error(err);
      const msg = err instanceof Error ? err.message : "Failed to rename chat";
      setToast({ msg, type: 'error' });
    }
  };

  const refresh_bookmarks = async () => {
    try {
      const res = await api.listBookmarks();
      setBookmarks(res.results || []);
    } catch (err) {
      console.error(err);
    }
  };

  useEffect(() => {
    setMessages(prev => prev.map(m => {
      const serverId = m.server_id ?? m.id;
      const bm = bookmarks.find(b => b.message_id === serverId);
      if (!bm) return { ...m, bookmarked: false, bookmark_id: undefined };
      return { ...m, bookmarked: true, bookmark_id: bm.bookmark_id };
    }));
  }, [bookmarks]);

  const bookmark_message = async (msg: Message) => {
    if (!current_session_id) return;
    const serverId = msg.server_id ?? msg.id;
    if (!msg.server_id) {
      setToast({ msg: "Bookmarking is ready after the message syncs.", type: 'info' });
      return;
    }
    try {
      const res = await api.createBookmark(current_session_id, serverId);
      setMessages(prev => prev.map(m => m.id === msg.id ? { ...m, bookmarked: true, bookmark_id: res.bookmark_id } : m));
      await refresh_bookmarks();
      setToast({ msg: "Bookmark saved", type: 'success' });
    } catch (err) {
      console.error(err);
      setToast({ msg: "Failed to bookmark", type: 'error' });
    }
  };

  const unbookmark_message = async (msg: Message) => {
    if (!msg.bookmark_id) return;
    try {
      await api.deleteBookmark(msg.bookmark_id);
      setMessages(prev => prev.map(m => m.id === msg.id ? { ...m, bookmarked: false, bookmark_id: undefined } : m));
      await refresh_bookmarks();
      setToast({ msg: "Bookmark removed", type: 'success' });
    } catch (err) {
      console.error(err);
      setToast({ msg: "Failed to remove bookmark", type: 'error' });
    }
  };

  const clear_all_bookmarks = async () => {
    if (!bookmarks.length) return;
    try {
      const toDelete = [...bookmarks];
      for (const bm of toDelete) {
        await api.deleteBookmark(bm.bookmark_id);
      }
      await refresh_bookmarks();
      setToast({ msg: "All bookmarks cleared", type: 'success' });
    } catch (err) {
      console.error(err);
      setToast({ msg: "Failed to clear bookmarks", type: 'error' });
    }
  };

  const search_history = async (query?: string, startDate?: string, endDate?: string) => {
    setIsSearching(true);
    try {
      const res = await api.searchHistory({ query, startDate, endDate });
      setSearchResults(res.results || []);
    } catch (err) {
      console.error(err);
      setToast({ msg: "Search failed", type: 'error' });
    } finally {
      setIsSearching(false);
    }
  };

  const clear_search = () => {
    setSearchResults([]);
  };

  const open_message = (sessionId: string, messageId: string) => {
    setPendingScrollTo(messageId);
    setHighlightedMessageId(messageId);
    if (current_session_id !== sessionId) {
      setCurrentSessionId(sessionId);
    }
  };

  const clear_pending_scroll = () => setPendingScrollTo(null);
  const clear_highlight = () => setHighlightedMessageId(null);

  return (
    <ChatContext.Provider value={{ 
      sessions, 
      current_session_id, 
      messages, 
      bookmarks,
      search_results,
      is_searching,
      pending_scroll_to,
      highlighted_message_id,
      
      // Loading State
      is_thinking, 
      loading_step,
      loading_progress,
      
      // Actions
      create_new_session, 
      switch_session, 
      send_message, 
      cancel_request,
      submit_feedback, 
      clear_chat, 
      delete_session,
      rename_session,
      search_history,
      clear_search,
      open_message,
      bookmark_message,
      unbookmark_message,
      refresh_bookmarks,
      clear_pending_scroll,
      clear_highlight,
      clear_all_bookmarks,
      refresh_sessions,
      
      // Citation State
      viewing_citation, 
      set_viewing_citation 
    }}>
      {children}
      {toast && <Toast message={toast.msg} type={toast.type} onClose={() => setToast(null)} />}
    </ChatContext.Provider>
  );
};

/**
 * *
 *  * Use_chat functionality.
 *  * @returns {any} The computed result.
 */
export const use_chat = () => {
  const context = useContext(ChatContext);
  if (!context) throw new Error('use_chat must be used within a ChatProvider');
  return context;
};
