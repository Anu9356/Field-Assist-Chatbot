import type { ChatSession, Message, ChatResponse, Document, Bookmark, SearchResult, WorkOrder, AppNotification } from '../types/index';

// --- CONFIGURATION ---
// Ensure this matches your running FastAPI URL
const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

// --------------------------------------------------------------------------
// IMPORTANT: Set this to 'false' to use the Real Python Backend!
const USE_MOCK_API = false;
// --------------------------------------------------------------------------

export interface ApiService {
  // Chat
  getSessions(): Promise<ChatSession[]>;
  getSessionMessages(sessionId: string): Promise<Message[]>;
  createSession(title?: string): Promise<ChatSession>;
  sendMessage(sessionId: string, text: string): Promise<ChatResponse>;
  submitFeedback(messageId: string, rating: 'positive' | 'negative', reason?: string): Promise<void>;
  deleteSession(sessionId: string): Promise<void>;
  updateSessionTitle(sessionId: string, title: string): Promise<ChatSession>;
  searchHistory(params: { query?: string; startDate?: string; endDate?: string; limit?: number; offset?: number }): Promise<{ results: SearchResult[]; count: number }>;

  // Bookmarks
  createBookmark(sessionId: string, messageId: string): Promise<Bookmark>;
  listBookmarks(limit?: number, offset?: number): Promise<{ results: Bookmark[]; count: number }>;
  deleteBookmark(bookmarkId: string): Promise<void>;

  // Documents (Placeholders for now)
  getDocuments(): Promise<Document[]>;
  uploadFiles(files: File[]): Promise<Document[]>;
  deleteDocument(id: string): Promise<void>;
  updateDocument(id: string, updates: Partial<Document>): Promise<Document>;
  getDocumentViewUrl(id: string): Promise<string>;

  // Work Orders
  listWorkOrders(params?: { location?: string; status?: string; limit?: number; offset?: number }): Promise<{ results: WorkOrder[]; count: number }>;
  updateWorkOrderStatus(workOrderId: string, status: string): Promise<WorkOrder>;

  // Field Assist (DB tool)
  getFieldAssistWorkOrders(userId: number): Promise<{ count: number; work_orders: Array<{ work_order_id: string; title: string; work_type: string }> }>;
  getFieldAssistEquipment(workOrderId: string): Promise<{ equipment_id: string; equipment_name: string; model: string }>;
  getWorkOrderHistory(workOrderId: string): Promise<any>;
  ingestHistoricalJob(sessionId: string, payload: Record<string, any>): Promise<any>;

  // Discrepancies
  reportDiscrepancy(data: {
    session_id: string;
    work_order_id: string;
    description: string;
    reality_details?: string;
    plan_details?: string;
    priority?: string;
  }): Promise<any>;
  updateDiscrepancy(id: string, data: { status: string; resolution_guidance?: string }): Promise<any>;

  // Data Entry Generic
  getTableData(domain: string): Promise<{ results: any[] }>;
  upsertTableData(domain: string, payload: Record<string, any>): Promise<{ status: string }>;

  // Notifications
  getNotifications(limit?: number, offset?: number): Promise<{ results: AppNotification[]; count: number }>;
  markNotificationRead(notificationId: string): Promise<any>;
}

const normalizeSession = (session: any): ChatSession => {
  return {
    id: session?.id ?? session?.session_id ?? session?.sessionId ?? '',
    title: session?.title ?? 'New Chat',
    created_at: session?.created_at ?? session?.updated_at ?? new Date().toISOString(),
    status: session?.status ?? session?.chat_status ?? null,
    work_order_id: session?.work_order_id ?? null,
  };
};

const normalizeMessage = (message: any, index: number): Message => {
  const role = message?.role === 'assistant' ? 'ai' : message?.role;
  const created = message?.timestamp ?? message?.created_at ?? new Date().toISOString();
  return {
    id: message?.id ?? `${created}-${index}`,
    server_id: message?.id ?? undefined,
    role: role ?? 'ai',
    content: message?.content ?? '',
    timestamp: created,
    citations: message?.citations,
    conflicts: message?.conflicts,
    confidence_score: message?.confidence_score,
    suggestions: message?.suggestions,
    is_error: message?.is_error,
    feedback: message?.feedback,
    analysis: message?.analysis,
    visual: message?.visual ?? null,
    comparison: message?.comparison ?? null,
  };
};

// ============================================================================
// 1. REAL API CLIENT (Chat Integrated)
// ============================================================================
class RealApiClient implements ApiService {

  /**
   * Generic fetch wrapper to handle errors and auth
   */
  private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    try {
      const token = localStorage.getItem('token');
      const headers: Record<string, string> = {
        'Content-Type': 'application/json',
      };
      if (token) {
        headers['Authorization'] = `Bearer ${token}`;
      }

      const response = await fetch(`${API_BASE_URL}${endpoint}`, {
        headers: {
          ...headers,
          ...(options.headers as object),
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
  
  // Data Entry APIs
  async getTableData(domain: string): Promise<{ results: any[] }> {
    return this.request<{ results: any[] }>(`/admin/table/${domain}`);
  }

  async upsertTableData(domain: string, payload: Record<string, any>): Promise<{ status: string }> {
    return this.request<{ status: string }>(`/admin/table/${domain}`, {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  }

  async sendMessage(_sessionId: string, text: string): Promise<ChatResponse> {
    if (!_sessionId) {
      throw new Error("Session ID is required");
    }
    const data = await this.request<any>(`/query/${_sessionId}`, {
      method: 'POST',
      body: JSON.stringify({ query: text })
    });

    const dbResponseRaw = data.db_response;
    const formatDbResponse = (val: any): string => {
      if (!val) return '';
      if (typeof val === 'string') return val;
      if (Array.isArray(val)) {
        const outputs = val
          .map((item) => {
            if (typeof item === 'string') return item;
            if (item && typeof item === 'object') {
              if (typeof item.output === 'string') return item.output;
              if (typeof item.message === 'string') return item.message;
              if (typeof item.error === 'string') return item.error;
            }
            return '';
          })
          .filter(Boolean);
        if (outputs.length) return outputs.join('\n\n');
        return ''; // Don't stringify empty arrays like [{"output": ""}] to the UI
      }
      if (typeof val === 'object') {
        if (typeof val.output === 'string') return val.output;
        if (typeof val.message === 'string') return val.message;
        if (typeof val.error === 'string') return val.error;
        return ''; // Don't stringify empty objects
      }
      return String(val);
    };
    const dbResponseText = formatDbResponse(dbResponseRaw);
    const answerText = data.answer ?? '';
    const combinedContent = dbResponseText
      ? `${dbResponseText}\n\n${answerText}`
      : answerText;

    const aiMessage: Message = {
      id: Date.now().toString(),
      server_id: undefined,
      role: 'ai',
      content: combinedContent,
      timestamp: new Date().toISOString(),
      confidence_score: data.confidence_score,
      visual: data.visual ?? null,
      comparison: data.comparison ?? null,
      // BUG FIX: Backend sends index/document_name/presigned_url — map correctly
      citations: (data.citations || []).map((c: any, i: number) => ({
        id: String(c.index ?? c.id ?? i),
        doc_name: c.document_name ?? c.doc_name ?? 'Unknown',
        page_number: c.page_number,
        preview_text: c.preview_text || c.text,
        file_url: c.file_url || data.highlighted_pdf_url
      })),
      analysis: data.n8n_response?.output
        ? data.n8n_response.output
        : (typeof data.n8n_response === 'object'
          ? JSON.stringify(data.n8n_response, null, 2)
          : String(data.n8n_response || '')),
    };

    return { message: aiMessage };
  }

  async deleteSession(sessionId: string): Promise<void> {
    await this.request<void>(`/chat/${sessionId}`, { method: 'DELETE' });
  }

  async updateSessionTitle(sessionId: string, title: string): Promise<ChatSession> {
    const res = await this.request<any>(`/chat/${sessionId}/title`, {
      method: 'PATCH',
      body: JSON.stringify({ title })
    });
    return normalizeSession(res);
  }

  async searchHistory(params: { query?: string; startDate?: string; endDate?: string; limit?: number; offset?: number }) {
    const qs = new URLSearchParams();
    if (params.query) qs.set('query', params.query);
    if (params.startDate) qs.set('start_date', params.startDate);
    if (params.endDate) qs.set('end_date', params.endDate);
    if (params.limit) qs.set('limit', String(params.limit));
    if (params.offset) qs.set('offset', String(params.offset));

    const res = await this.request<any>(`/chat/search?${qs.toString()}`);
    const results = (res?.results || []).map((r: any) => ({
      message_id: r.message_id,
      session_id: r.session_id,
      session_title: r.session_title,
      role: r.role === 'assistant' ? 'ai' : r.role,
      content: r.content,
      created_at: r.created_at,
      summary: r.summary,
      deep_link: r.deep_link,
    })) as SearchResult[];
    return { results, count: res?.count ?? results.length };
  }

  async createBookmark(sessionId: string, messageId: string): Promise<Bookmark> {
    const res = await this.request<any>(`/chat/${sessionId}/bookmark`, {
      method: 'POST',
      body: JSON.stringify({ message_id: messageId }),
    });
    return res as Bookmark;
  }

  async listBookmarks(limit: number = 50, offset: number = 0): Promise<{ results: Bookmark[]; count: number }> {
    const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    const res = await this.request<any>(`/chat/bookmarks?${qs.toString()}`);
    return { results: res?.results || [], count: res?.count ?? 0 };
  }

  async deleteBookmark(bookmarkId: string): Promise<void> {
    await this.request<void>(`/chat/bookmarks/${bookmarkId}`, { method: 'DELETE' });
  }

  // --- DOCUMENTS (INTEGRATED) ---

  async getDocuments(): Promise<Document[]> {
    return this.request<Document[]>('/admin/get_documents');
  }

  async uploadFiles(files: File[]): Promise<Document[]> {
    const formData = new FormData();
    files.forEach(f => formData.append('files', f));

    const token = localStorage.getItem('token');
    const headers: Record<string, string> = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const res = await fetch(`${API_BASE_URL}/admin/upload`, {
      method: 'POST',
      headers,
      body: formData
    });

    if (!res.ok) throw new Error("Upload failed");
    return res.json();
  }

  async deleteDocument(id: string): Promise<void> {
    const params = new URLSearchParams({ document_name: id });
    await this.request<void>(`/admin/document?${params.toString()}`, {
      method: 'DELETE'
    });
  }

  async getDocumentViewUrl(id: string): Promise<string> {
    return `${API_BASE_URL}/documents/${id}/view`;
  }

  // --- WORK ORDERS ---
  async listWorkOrders(params: { location?: string; status?: string; limit?: number; offset?: number } = {}) {
    const qs = new URLSearchParams();
    if (params.location) qs.set('location', params.location);
    if (params.status) qs.set('status', params.status);
    if (params.limit) qs.set('limit', String(params.limit));
    if (params.offset) qs.set('offset', String(params.offset));
    const res = await this.request<any>(`/work-orders?${qs.toString()}`);
    return { results: res?.results || [], count: res?.count ?? 0 };
  }

  async updateWorkOrderStatus(workOrderId: string, status: string): Promise<WorkOrder> {
    const res = await this.request<any>(`/work-orders/${encodeURIComponent(workOrderId)}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    });
    return res as WorkOrder;
  }

  // --- FIELD ASSIST ---
  async getFieldAssistWorkOrders(userId: number) {
    const res = await this.request<any>(`/field-assist/work-orders?user_id=${encodeURIComponent(String(userId))}`);
    return res as { count: number; work_orders: Array<{ work_order_id: string; title: string; work_type: string }> };
  }

  async getFieldAssistEquipment(workOrderId: string) {
    const res = await this.request<any>(`/field-assist/equipment?work_order_id=${encodeURIComponent(workOrderId)}`);
    return res as { equipment_id: string; equipment_name: string; model: string };
  }

  async getWorkOrderHistory(workOrderId: string) {
    const res = await this.request<any>(`/field-assist/work-order-history?work_order_id=${encodeURIComponent(workOrderId)}`);
    return res;
  }

  async ingestHistoricalJob(sessionId: string, payload: Record<string, any>) {
    const res = await this.request<any>(`/historical-jobs/ingest/${encodeURIComponent(sessionId)}`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    return res;
  }

  // --- DISCREPANCIES ---
  async reportDiscrepancy(data: any) {
    return this.request<any>('/discrepancy', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  async getDiscrepancies(params: any = {}) {
    const qs = new URLSearchParams();
    if (params.status) qs.set('status', params.status);
    if (params.work_order_id) qs.set('work_order_id', params.work_order_id);
    if (params.limit) qs.set('limit', String(params.limit));
    if (params.offset) qs.set('offset', String(params.offset));
    const res = await this.request<any>(`/discrepancies?${qs.toString()}`);
    return { results: res?.results || [], count: res?.count ?? 0 };
  }

  async getDiscrepancyById(id: string) {
    return this.request<any>(`/discrepancy/${id}`);
  }

  async updateDiscrepancy(id: string, data: any) {
    return this.request<any>(`/discrepancy/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    });
  }

  // --- NOTIFICATIONS ---
  async getNotifications(limit: number = 50, offset: number = 0) {
    const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    return this.request<{ results: AppNotification[]; count: number }>(`/notifications?${qs.toString()}`);
  }

  async markNotificationRead(notificationId: string) {
    return this.request<any>(`/notifications/${notificationId}/read`, {
      method: 'PATCH'
    });
  }

  // --- PLACEHOLDERS (Session mgmt if not ready on backend) ---
  async getSessions() { 
    const sessions = await this.request<any[]>('/chat/list');
    return (sessions || []).map(normalizeSession);
  } 
  async getSessionMessages(id: string) { 
    const res = await this.request<any>(`/chat/${id}/history`);
    const messages = res?.messages || [];
    return messages.map((m: any, i: number) => normalizeMessage(m, i));
  }
  
  async createSession(title: string = "New Chat") { 
    const session = await this.request<any>(`/chat/new?title=${encodeURIComponent(title)}`, { method: 'POST' });
    return normalizeSession(session);
  }
  async submitFeedback(_msgId: string, _rating: 'positive' | 'negative', _reason?: string) { return; }
  async updateDocument(_id: string, _updates: Partial<Document>) { return {} as Document; }
}

// ============================================================================
// 2. MOCK API CLIENT (Legacy)
// ============================================================================
class MockApiClient implements ApiService {
  messages: any;
  async getSessions() { return []; }
  async getSessionMessages() { return []; }
  async createSession() { return { id: '1', title: 'Mock', created_at: '' }; }
  async deleteSession() { }
  async updateSessionTitle() { return { id: '1', title: 'Mock', created_at: '' } as ChatSession; }
  async searchHistory() { return { results: [], count: 0 }; }
  async createBookmark() { return {} as Bookmark; }
  async listBookmarks() { return { results: [], count: 0 }; }
  async deleteBookmark() { }

  async sendMessage(id: string, text: string) {
    await this.wait(2000); // Simulate AI Thinking

    // Add User Message
    if (!this.messages[id]) this.messages[id] = [];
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

  async reportDiscrepancy(_data: any) { return { status: 'mock' }; }
  async getDiscrepancyById(_id: string) { return null; }
  async getDiscrepancies(_params: any = {}) { return { results: [], count: 0 }; }
  async updateDiscrepancy(_id: string, _data: any) { return { status: 'mock' }; }

  // Notifications
  async getNotifications(_limit: number = 50, _offset: number = 0) { return { results: [], count: 0 }; }
  async markNotificationRead(_id: string) { return { status: 'mock' }; }

  // Other missing methods
  async getFieldAssistWorkOrders(_userId: number) { return { count: 0, work_orders: [] }; }
  async getFieldAssistEquipment(_workOrderId: string) { return {} as any; }
  async getWorkOrderHistory(_workOrderId: string) { return {}; }
  async ingestHistoricalJob(_sessionId: string, _payload: Record<string, any>) { return {}; }
  async listWorkOrders(_params: any = {}) { return { results: [], count: 0 }; }
  async updateWorkOrderStatus(_workOrderId: string, _status: string) { return {} as any; }
  async getDocumentViewUrl(_id: string) { return '#'; }
  async uploadFiles(_files: File[]) { return []; }
  async getDocuments() { return []; }
  async deleteDocument(_id: string) { }
  async updateDocument(_id: string, _updates: Partial<Document>) { return {} as any; }
  async submitFeedback(_msgId: string, _rating: 'positive' | 'negative', _reason?: string) { return; }

  wait(ms: number) {
    return new Promise(resolve => setTimeout(resolve, ms));
  }
}

export const api = USE_MOCK_API ? new MockApiClient() : new RealApiClient();
