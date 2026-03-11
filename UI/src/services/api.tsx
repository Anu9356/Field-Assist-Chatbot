import type { ChatSession, Message, ChatResponse, Document } from '../types/index';

// --- CONFIGURATION ---
// Ensure this matches your running FastAPI URL
const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

// --------------------------------------------------------------------------
// IMPORTANT: Set this to 'false' to use the Real Python Backend!
const USE_MOCK_API = false; 
// --------------------------------------------------------------------------

interface ApiService {
  // Chat
  getSessions(): Promise<ChatSession[]>;
  getSessionMessages(sessionId: string): Promise<Message[]>;
  createSession(title?: string): Promise<ChatSession>;
  sendMessage(sessionId: string, text: string): Promise<ChatResponse>;
  submitFeedback(messageId: string, rating: 'positive' | 'negative', reason?: string): Promise<void>;
  
  // Documents (Placeholders for now)
  getDocuments(): Promise<Document[]>;
  uploadFiles(files: File[]): Promise<Document[]>;
  deleteDocument(id: string): Promise<void>;
  updateDocument(id: string, updates: Partial<Document>): Promise<Document>;
  getDocumentViewUrl(id: string): Promise<string>;
}

// ============================================================================
// 1. REAL API CLIENT (Chat Integrated)
// ============================================================================
class RealApiClient implements ApiService {
  
  /**
   * Generic fetch wrapper to handle errors
   */
  private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    try {
      const response = await fetch(`${API_BASE_URL}${endpoint}`, {
        headers: { 
          'Content-Type': 'application/json',
        },
        ...options,
      });

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        throw new Error(errorData.detail || `API Error: ${response.status} ${response.statusText}`);
      }

      return response.json();
    } catch (err) {
      console.error(`API Request Failed: ${endpoint}`, err);
      throw err;
    }
  }

  async sendMessage(sessionId: string, text: string): Promise<ChatResponse> {
    // BUG FIX: Use /chat/{sessionId} — returns visual, conflicts, metadata
    // /query endpoint does NOT return the visual payload
    const data = await this.request<any>(`/chat/${sessionId}`, {
      method: 'POST',
      body: JSON.stringify({ query: text })
    });

    const aiMessage: Message = {
      id: Date.now().toString(),
      role: 'ai',
      content: data.answer,
      timestamp: new Date().toISOString(),
      confidence_score: data.confidence_score,
      // BUG FIX: Backend sends index/document_name/presigned_url — map correctly
      citations: (data.citations || []).map((c: any, i: number) => ({
        id: String(c.index ?? c.id ?? i),
        doc_name: c.document_name ?? c.doc_name ?? 'Unknown',
        page_number: c.page_number,
        preview_text: c.section_title ?? c.preview_text ?? c.text ?? '',
        file_url: c.presigned_url ?? c.file_url ?? data.highlighted_pdf_url,
      })),
      analysis: data.n8n_response?.output
        ? data.n8n_response.output
        : (typeof data.n8n_response === 'object'
            ? JSON.stringify(data.n8n_response, null, 2)
            : String(data.n8n_response || '')),
      visual: data.visual ?? null,   // EPIC-04: diagram viewer payload
    };

    return { message: aiMessage };
  }

  // --- DOCUMENTS (INTEGRATED) ---

  async getDocuments(): Promise<Document[]> {
    // Hits the GET /admin/documents endpoint in main.py
    return this.request<Document[]>('/admin/get_documents');
  }

  async uploadFiles(files: File[]): Promise<Document[]> {
    const formData = new FormData();
    files.forEach(f => formData.append('files', f)); // 'files' matches FastAPI parameter
    
    // We use raw fetch here because we need to NOT set Content-Type to json
    // (browser sets multipart/form-data boundary automatically)
    const res = await fetch(`${API_BASE_URL}/admin/upload`, { 
        method: 'POST', 
        body: formData 
    });
    
    if (!res.ok) throw new Error("Upload failed");
    return res.json();
  }

  async deleteDocument(id: string): Promise<void> {
    // Backend expects: DELETE /admin/document?document_name=...
    const params = new URLSearchParams({ document_name: id });
    await this.request<void>(`/admin/document?${params.toString()}`, { 
      method: 'DELETE' 
    });
  }

  async getDocumentViewUrl(id: string): Promise<string> {
    return `${API_BASE_URL}/documents/${id}/view`;
  }

  // --- SESSION MANAGEMENT (real backend endpoints) ---

  async getSessions(): Promise<ChatSession[]> {
    try {
      const data = await this.request<any[]>('/chat/list');
      return (data || []).map((s: any) => ({
        id: String(s.session_id ?? s.id),
        title: s.title ?? 'Chat',
        created_at: s.created_at ?? new Date().toISOString(),
      }));
    } catch {
      return []; // non-fatal — app works without session list
    }
  }

  async getSessionMessages(sessionId: string): Promise<Message[]> {
    try {
      const data = await this.request<any>(`/chat/${sessionId}/history`);
      return (data?.messages || []).map((m: any) => ({
        id: m.id ?? Date.now().toString(),
        role: m.role === 'user' ? 'user' : 'ai',
        content: m.content ?? '',
        timestamp: m.timestamp ?? new Date().toISOString(),
        citations: m.citations ?? [],
        visual: m.visual ?? null,
      }));
    } catch {
      return [];
    }
  }

  async createSession(title: string = 'New Chat'): Promise<ChatSession> {
    // Calls POST /chat/new on the backend — returns a real DB session_id
    const data = await this.request<any>('/chat/new', {
      method: 'POST',
      body: JSON.stringify({ title }),
    });
    return {
      id: String(data.session_id ?? data.id),
      title: data.title ?? title,
      created_at: data.created_at ?? new Date().toISOString(),
    };
  }

  async submitFeedback() {}
  async updateDocument(id: string, updates: Partial<Document>) { return {} as Document; }
}

// ============================================================================
// 2. MOCK API CLIENT (Legacy)
// ============================================================================
class MockApiClient implements ApiService {
  messages: any;
  async getSessions() { return []; }
  async getSessionMessages() { return []; }
  async createSession() { return { id: '1', title: 'Mock', created_at: '' }; }
  
  async sendMessage(id: string, text: string) {
    await this.wait(2000); // Simulate AI Thinking
    
    // Add User Message
    if(!this.messages[id]) this.messages[id] = [];
    this.messages[id].push({ id: Date.now().toString(), role: 'user', content: text, timestamp: new Date().toISOString() });
    
    // Add AI Message
    const aiMsg: Message = {
      id: (Date.now() + 1).toString(), 
      role: 'ai', 
      content: `Here is the info about **${text}**.\n\n### Specifications\n| Type | Value |\n| :--- | :--- |\n| Max Pressure | 500 PSI |\n| Flow Rate | 20 L/min |\n\nCheck the manual [1] for more details.`, 
      timestamp: new Date().toISOString(),
      citations: [{
        id: 'c1', doc_name: 'Manual v1', page_number: 10, preview_text: 'Ref section 10', file_url: undefined
      }]
    };
    this.messages[id].push(aiMsg);
    
    return { message: aiMsg };
  }
  wait(arg0: number) {
    throw new Error('Method not implemented.');
  }
  
  async submitFeedback() {}
  async getDocuments() { return []; }
  async uploadFiles() { return []; }
  async deleteDocument() {}
  async updateDocument() { return {} as any; }
  async getDocumentViewUrl() { return '#'; }
}

export const api = USE_MOCK_API ? new MockApiClient() : new RealApiClient();