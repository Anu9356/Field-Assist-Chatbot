import type { ChatSession, Message, ChatResponse, Document } from '../types';

// --- CONFIGURATION ---
const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';

// --------------------------------------------------------------------------
// TOGGLE THIS: Set to 'false' when your backend is ready!
const USE_MOCK_API = true; 
// --------------------------------------------------------------------------

// --- INTERFACE ---
// Both Real and Mock clients must implement this standard set of methods
interface ApiService {
  // Chat
  getSessions(): Promise<ChatSession[]>;
  getSessionMessages(sessionId: string): Promise<Message[]>;
  createSession(title?: string): Promise<ChatSession>;
  sendMessage(sessionId: string, text: string): Promise<ChatResponse>;
  submitFeedback(messageId: string, rating: 'positive' | 'negative', reason?: string): Promise<void>;
  
  // Documents
  getDocuments(): Promise<Document[]>;
  uploadFiles(files: File[]): Promise<Document[]>;
  deleteDocument(id: string): Promise<void>;
  updateDocument(id: string, updates: Partial<Document>): Promise<Document>;
  getDocumentViewUrl(id: string): Promise<string>;
}

// ============================================================================
// 1. REAL API CLIENT (Uses fetch + this.request)
// ============================================================================
class RealApiClient implements ApiService {
  
  // Private helper for fetch boilerplate
  private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    const response = await fetch(`${API_BASE_URL}${endpoint}`, {
      headers: { 'Content-Type': 'application/json' },
      ...options,
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.message || `API Error: ${response.statusText}`);
    }
    return response.json();
  }

  async getSessions() { return this.request<ChatSession[]>('/sessions'); }
  async getSessionMessages(id: string) { return this.request<Message[]>(`/sessions/${id}/messages`); }
  
  async createSession(title: string = "New Chat") {
    return this.request<ChatSession>('/sessions', {
      method: 'POST', body: JSON.stringify({ title })
    });
  }

  async sendMessage(sessionId: string, text: string) {
    return this.request<ChatResponse>('/chat', {
      method: 'POST', body: JSON.stringify({ session_id: sessionId, message: text })
    });
  }

  async submitFeedback(messageId: string, rating: 'positive' | 'negative', reason?: string) {
    return this.request<void>('/feedback', {
      method: 'POST', body: JSON.stringify({ message_id: messageId, rating, reason })
    });
  }

  async getDocuments() { return this.request<Document[]>('/documents'); }
  
  async uploadFiles(files: File[]) {
    const formData = new FormData();
    files.forEach(f => formData.append('files', f));
    // Note: Fetch handles Content-Type for FormData automatically
    const res = await fetch(`${API_BASE_URL}/upload`, { method: 'POST', body: formData });
    if (!res.ok) throw new Error("Upload failed");
    return res.json();
  }

  async deleteDocument(id: string) {
    return this.request<void>(`/documents/${id}`, { method: 'DELETE' });
  }

  async updateDocument(id: string, updates: Partial<Document>) {
    return this.request<Document>(`/documents/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(updates)
    });
  }

  async getDocumentViewUrl(id: string) {
    return `${API_BASE_URL}/documents/${id}/view`;
  }
}

// ============================================================================
// 2. MOCK API CLIENT (Uses In-Memory Arrays)
// ============================================================================
class MockApiClient implements ApiService {
  // Mock Data Storage
  private sessions: ChatSession[] = [
    { id: '1', title: 'Hydraulic Pump Issue', created_at: new Date().toISOString() },
  ];
  
  private messages: Record<string, Message[]> = {
    '1': [
      { id: 'm1', role: 'user', content: 'Why is the main pump overheating?', timestamp: new Date().toISOString() },
      { id: 'm2', role: 'ai', content: 'Overheating is usually caused by low fluid levels.', timestamp: new Date().toISOString() }
    ],
  };

  private documents: Document[] = [
    { id: 'd1', name: 'Pump_Manual_v2.pdf', type: 'PDF', size: '2.4 MB', uploaded_at: '2023-10-12', status: 'Ready', tags: ['manual', 'pump'] },
    { id: 'd2', name: 'Safety_Guide_2024.docx', type: 'DOCX', size: '1.1 MB', uploaded_at: '2023-11-05', status: 'Indexing', tags: ['safety'] }
  ];

  // Helper to simulate network delay
  private async wait(ms = 800) { return new Promise(resolve => setTimeout(resolve, ms)); }

  async getSessions() { await this.wait(); return [...this.sessions]; }
  
  async getSessionMessages(id: string) { await this.wait(); return this.messages[id] || []; }
  
  async createSession(title: string) {
    await this.wait();
    const newSession = { id: Date.now().toString(), title, created_at: new Date().toISOString() };
    this.sessions.unshift(newSession);
    return newSession;
  }
  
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
      citations: [{ id: 'c1', doc_name: 'Manual v1', page_number: 10, preview_text: 'Ref section 10' }]
    };
    this.messages[id].push(aiMsg);
    
    return { message: aiMsg };
  }
  
  async submitFeedback() { await this.wait(); }

  // --- Document Methods ---

  async getDocuments() { 
    await this.wait(); 
    return [...this.documents]; 
  }
  
  async uploadFiles(files: File[]) {
    await this.wait(1500);
    const newDocs: Document[] = files.map((f, i) => ({
      id: `new_${Date.now()}_${i}`,
      name: f.name,
      type: f.name.split('.').pop()?.toUpperCase() || 'FILE',
      size: `${(f.size / 1024 / 1024).toFixed(2)} MB`,
      uploaded_at: new Date().toISOString(),
      status: 'Indexing'
    }));
    // Simulate updating list
    this.documents = [...newDocs, ...this.documents];
    return newDocs;
  }

  // FIXED: Manipulate local array instead of using this.request
  async deleteDocument(id: string) {
    await this.wait(500);
    this.documents = this.documents.filter(d => d.id !== id);
  }

  // FIXED: Manipulate local array instead of using this.request
  async updateDocument(id: string, updates: Partial<Document>) {
    await this.wait(500);
    const index = this.documents.findIndex(d => d.id === id);
    if (index !== -1) {
      this.documents[index] = { ...this.documents[index], ...updates };
      return this.documents[index];
    }
    throw new Error("Document not found");
  }

  async getDocumentViewUrl(id: string) {
    return `#view-doc-${id}`; // Dummy link for mock
  }
}

// Export based on flag
export const api = USE_MOCK_API ? new MockApiClient() : new RealApiClient();