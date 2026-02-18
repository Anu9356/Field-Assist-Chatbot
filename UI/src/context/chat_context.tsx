import { createContext, useContext, useState, useEffect, useRef, type ReactNode } from 'react';
import { api } from '../services/api'; 
import type { Message, ChatSession, Citation } from '../types';
import { Toast, type ToastType } from '../components/ui/toast/toast';

interface ChatContextType {
  sessions: ChatSession[];
  current_session_id: string | null;
  messages: Message[];
  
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
  
  // Citations
  viewing_citation: Citation | null;
  set_viewing_citation: (citation: Citation | null) => void;
}

const ChatContext = createContext<ChatContextType | undefined>(undefined);

export const ChatProvider = ({ children }: { children: ReactNode }) => {
  // Data State
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [current_session_id, setCurrentSessionId] = useState<string | null>(null);
  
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

  return (
    <ChatContext.Provider value={{ 
      sessions, 
      current_session_id, 
      messages, 
      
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
      
      // Citation State
      viewing_citation, 
      set_viewing_citation 
    }}>
      {children}
      {toast && <Toast message={toast.msg} type={toast.type} onClose={() => setToast(null)} />}
    </ChatContext.Provider>
  );
};

export const use_chat = () => {
  const context = useContext(ChatContext);
  if (!context) throw new Error('use_chat must be used within a ChatProvider');
  return context;
};