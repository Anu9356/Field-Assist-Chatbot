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

/**
 * *
 *  * Normalize Session functionality.
 *  * @param {any} session - The session parameter.
 *  * @returns {ChatSession} The computed result.
 */
const normalizeSession = (session: any): ChatSession => {
  return {
    id: session?.id ?? session?.session_id ?? session?.sessionId ?? '',
    title: session?.title ?? 'New Chat',
    created_at: session?.created_at ?? session?.updated_at ?? new Date().toISOString(),
    status: session?.status ?? session?.chat_status ?? null,
    work_order_id: session?.work_order_id ?? null,
  };
};

/**
 * *
 *  * Normalize Message functionality.
 *  * @param {any} message - The message parameter.
 *  * @param {number} index - The index parameter.
 *  * @returns {Message} The computed result.
 */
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
/**
 * *
 *  * Class RealApiClient.
 *
 */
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
  /**
     * *
     *  * Get Table Data functionality.
     *  * @param {string} domain - The domain parameter.
     *  * @returns {Promise<{ results: any[] }>} The computed result.
     */
    async getTableData(domain: string): Promise<{ results: any[] }> {
    return this.request<{ results: any[] }>(`/admin/table/${domain}`);
  }

  /**
     * *
     *  * Upsert Table Data functionality.
     *  * @param {string} domain - The domain parameter.
     *  * @param {Record<string, any>} payload - The payload parameter.
     *  * @returns {Promise<{ status: string }>} The computed result.
     */
    async upsertTableData(domain: string, payload: Record<string, any>): Promise<{ status: string }> {
    return this.request<{ status: string }>(`/admin/table/${domain}`, {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  }

  /**
     * *
     *  * Send Message functionality.
     *  * @param {string} _sessionId - The _sessionId parameter.
     *  * @param {string} text - The text parameter.
     *  * @returns {Promise<ChatResponse>} The computed result.
     */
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

  /**
     * *
     *  * Delete Session functionality.
     *  * @param {string} sessionId - The sessionId parameter.
     *  * @returns {Promise<void>} The computed result.
     */
    async deleteSession(sessionId: string): Promise<void> {
    await this.request<void>(`/chat/${sessionId}`, { method: 'DELETE' });
  }

  /**
     * *
     *  * Update Session Title functionality.
     *  * @param {string} sessionId - The sessionId parameter.
     *  * @param {string} title - The title parameter.
     *  * @returns {Promise<ChatSession>} The computed result.
     */
    async updateSessionTitle(sessionId: string, title: string): Promise<ChatSession> {
    const res = await this.request<any>(`/chat/${sessionId}/title`, {
      method: 'PATCH',
      body: JSON.stringify({ title })
    });
    return normalizeSession(res);
  }

  /**
     * *
     *  * Search History functionality.
     *  * @param {{ query?: string; startDate?: string; endDate?: string; limit?: number; offset?: number }} params - The params parameter.
     *  * @returns {any} The computed result.
     */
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

  /**
     * *
     *  * Create Bookmark functionality.
     *  * @param {string} sessionId - The sessionId parameter.
     *  * @param {string} messageId - The messageId parameter.
     *  * @returns {Promise<Bookmark>} The computed result.
     */
    async createBookmark(sessionId: string, messageId: string): Promise<Bookmark> {
    const res = await this.request<any>(`/chat/${sessionId}/bookmark`, {
      method: 'POST',
      body: JSON.stringify({ message_id: messageId }),
    });
    return res as Bookmark;
  }

  /**
     * *
     *  * List Bookmarks functionality.
     *  * @param {number} limit - The limit parameter.
     *  * @param {number} offset - The offset parameter.
     *  * @returns {Promise<{ results: Bookmark[]; count: number }>} The computed result.
     */
    async listBookmarks(limit: number = 50, offset: number = 0): Promise<{ results: Bookmark[]; count: number }> {
    const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    const res = await this.request<any>(`/chat/bookmarks?${qs.toString()}`);
    return { results: res?.results || [], count: res?.count ?? 0 };
  }

  /**
     * *
     *  * Delete Bookmark functionality.
     *  * @param {string} bookmarkId - The bookmarkId parameter.
     *  * @returns {Promise<void>} The computed result.
     */
    async deleteBookmark(bookmarkId: string): Promise<void> {
    await this.request<void>(`/chat/bookmarks/${bookmarkId}`, { method: 'DELETE' });
  }

  // --- DOCUMENTS (INTEGRATED) ---

  /**
     * *
     *  * Get Documents functionality.
     *  * @returns {Promise<Document[]>} The computed result.
     */
    async getDocuments(): Promise<Document[]> {
    return this.request<Document[]>('/admin/get_documents');
  }

  /**
     * *
     *  * Upload Files functionality.
     *  * @param {File[]} files - The files parameter.
     *  * @returns {Promise<Document[]>} The computed result.
     */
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

  /**
     * *
     *  * Delete Document functionality.
     *  * @param {string} id - The id parameter.
     *  * @returns {Promise<void>} The computed result.
     */
    async deleteDocument(id: string): Promise<void> {
    const params = new URLSearchParams({ document_name: id });
    await this.request<void>(`/admin/document?${params.toString()}`, {
      method: 'DELETE'
    });
  }

  /**
     * *
     *  * Get Document View Url functionality.
     *  * @param {string} id - The id parameter.
     *  * @returns {Promise<string>} The computed result.
     */
    async getDocumentViewUrl(id: string): Promise<string> {
    return `${API_BASE_URL}/documents/${id}/view`;
  }

  // --- WORK ORDERS ---
  /**
     * *
     *  * List Work Orders functionality.
     *  * @param {{ location?: string; status?: string; limit?: number; offset?: number }} params - The params parameter.
     *  * @returns {any} The computed result.
     */
    async listWorkOrders(params: { location?: string; status?: string; limit?: number; offset?: number } = {}) {
    const qs = new URLSearchParams();
    if (params.location) qs.set('location', params.location);
    if (params.status) qs.set('status', params.status);
    if (params.limit) qs.set('limit', String(params.limit));
    if (params.offset) qs.set('offset', String(params.offset));
    const res = await this.request<any>(`/work-orders?${qs.toString()}`);
    return { results: res?.results || [], count: res?.count ?? 0 };
  }

  /**
     * *
     *  * Update Work Order Status functionality.
     *  * @param {string} workOrderId - The workOrderId parameter.
     *  * @param {string} status - The status parameter.
     *  * @returns {Promise<WorkOrder>} The computed result.
     */
    async updateWorkOrderStatus(workOrderId: string, status: string): Promise<WorkOrder> {
    const res = await this.request<any>(`/work-orders/${encodeURIComponent(workOrderId)}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    });
    return res as WorkOrder;
  }

  // --- FIELD ASSIST ---
  /**
     * *
     *  * Get Field Assist Work Orders functionality.
     *  * @param {number} userId - The userId parameter.
     *  * @returns {any} The computed result.
     */
    async getFieldAssistWorkOrders(userId: number) {
    const res = await this.request<any>(`/field-assist/work-orders?user_id=${encodeURIComponent(String(userId))}`);
    return res as { count: number; work_orders: Array<{ work_order_id: string; title: string; work_type: string }> };
  }

  /**
     * *
     *  * Get Field Assist Equipment functionality.
     *  * @param {string} workOrderId - The workOrderId parameter.
     *  * @returns {any} The computed result.
     */
    async getFieldAssistEquipment(workOrderId: string) {
    const res = await this.request<any>(`/field-assist/equipment?work_order_id=${encodeURIComponent(workOrderId)}`);
    return res as { equipment_id: string; equipment_name: string; model: string };
  }

  /**
     * *
     *  * Get Work Order History functionality.
     *  * @param {string} workOrderId - The workOrderId parameter.
     *  * @returns {any} The computed result.
     */
    async getWorkOrderHistory(workOrderId: string) {
    const res = await this.request<any>(`/field-assist/work-order-history?work_order_id=${encodeURIComponent(workOrderId)}`);
    return res;
  }

  /**
     * *
     *  * Ingest Historical Job functionality.
     *  * @param {string} sessionId - The sessionId parameter.
     *  * @param {Record<string, any>} payload - The payload parameter.
     *  * @returns {any} The computed result.
     */
    async ingestHistoricalJob(sessionId: string, payload: Record<string, any>) {
    const res = await this.request<any>(`/historical-jobs/ingest/${encodeURIComponent(sessionId)}`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    return res;
  }

  // --- DISCREPANCIES ---
  /**
     * *
     *  * Report Discrepancy functionality.
     *  * @param {any} data - The data parameter.
     *  * @returns {any} The computed result.
     */
    async reportDiscrepancy(data: any) {
    return this.request<any>('/discrepancy', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  /**
     * *
     *  * Get Discrepancies functionality.
     *  * @param {any} params - The params parameter.
     *  * @returns {any} The computed result.
     */
    async getDiscrepancies(params: any = {}) {
    const qs = new URLSearchParams();
    if (params.status) qs.set('status', params.status);
    if (params.work_order_id) qs.set('work_order_id', params.work_order_id);
    if (params.limit) qs.set('limit', String(params.limit));
    if (params.offset) qs.set('offset', String(params.offset));
    const res = await this.request<any>(`/discrepancies?${qs.toString()}`);
    return { results: res?.results || [], count: res?.count ?? 0 };
  }

  /**
     * *
     *  * Get Discrepancy By Id functionality.
     *  * @param {string} id - The id parameter.
     *  * @returns {any} The computed result.
     */
    async getDiscrepancyById(id: string) {
    return this.request<any>(`/discrepancy/${id}`);
  }

  /**
     * *
     *  * Update Discrepancy functionality.
     *  * @param {string} id - The id parameter.
     *  * @param {any} data - The data parameter.
     *  * @returns {any} The computed result.
     */
    async updateDiscrepancy(id: string, data: any) {
    return this.request<any>(`/discrepancy/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    });
  }

  // --- NOTIFICATIONS ---
  /**
     * *
     *  * Get Notifications functionality.
     *  * @param {number} limit - The limit parameter.
     *  * @param {number} offset - The offset parameter.
     *  * @returns {any} The computed result.
     */
    async getNotifications(limit: number = 50, offset: number = 0) {
    const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    return this.request<{ results: AppNotification[]; count: number }>(`/notifications?${qs.toString()}`);
  }

  /**
     * *
     *  * Mark Notification Read functionality.
     *  * @param {string} notificationId - The notificationId parameter.
     *  * @returns {any} The computed result.
     */
    async markNotificationRead(notificationId: string) {
    return this.request<any>(`/notifications/${notificationId}/read`, {
      method: 'PATCH'
    });
  }

  // --- PLACEHOLDERS (Session mgmt if not ready on backend) ---
  /**
     * *
     *  * Get Sessions functionality.
     *  * @returns {any} The computed result.
     */
    async getSessions() { 
    const sessions = await this.request<any[]>('/chat/list');
    return (sessions || []).map(normalizeSession);
  } 
  /**
     * *
     *  * Get Session Messages functionality.
     *  * @param {string} id - The id parameter.
     *  * @returns {any} The computed result.
     */
    async getSessionMessages(id: string) { 
    const res = await this.request<any>(`/chat/${id}/history`);
    const messages = res?.messages || [];
    return messages.map((m: any, i: number) => normalizeMessage(m, i));
  }
  
  /**
     * *
     *  * Create Session functionality.
     *  * @param {string} title - The title parameter.
     *  * @returns {any} The computed result.
     */
    async createSession(title: string = "New Chat") { 
    const session = await this.request<any>(`/chat/new?title=${encodeURIComponent(title)}`, { method: 'POST' });
    return normalizeSession(session);
  }
  /**
     * *
     *  * Submit Feedback functionality.
     *  * @param {string} _msgId - The _msgId parameter.
     *  * @param {'positive' | 'negative'} _rating - The _rating parameter.
     *  * @param {string} _reason - The _reason parameter.
     *  * @returns {any} The computed result.
     */
    async submitFeedback(_msgId: string, _rating: 'positive' | 'negative', _reason?: string) { return; }
  /**
     * *
     *  * Update Document functionality.
     *  * @param {string} _id - The _id parameter.
     *  * @param {Partial<Document>} _updates - The _updates parameter.
     *  * @returns {any} The computed result.
     */
    async updateDocument(_id: string, _updates: Partial<Document>) { return {} as Document; }
}

// ============================================================================
// 2. MOCK API CLIENT (Legacy)
// ============================================================================
/**
 * *
 *  * Class MockApiClient.
 *
 */
class MockApiClient implements ApiService {
  messages: any;
  /**
     * *
     *  * Get Sessions functionality.
     *  * @returns {any} The computed result.
     */
    async getSessions() { return []; }
  /**
     * *
     *  * Get Session Messages functionality.
     *  * @returns {any} The computed result.
     */
    async getSessionMessages() { return []; }
  /**
     * *
     *  * Create Session functionality.
     *  * @returns {any} The computed result.
     */
    async createSession() { return { id: '1', title: 'Mock', created_at: '' }; }
  /**
     * *
     *  * Delete Session functionality.
     *  * @returns {any} The computed result.
     */
    async deleteSession() { }
  /**
     * *
     *  * Update Session Title functionality.
     *  * @returns {any} The computed result.
     */
    async updateSessionTitle() { return { id: '1', title: 'Mock', created_at: '' } as ChatSession; }
  /**
     * *
     *  * Search History functionality.
     *  * @returns {any} The computed result.
     */
    async searchHistory() { return { results: [], count: 0 }; }
  /**
     * *
     *  * Create Bookmark functionality.
     *  * @returns {any} The computed result.
     */
    async createBookmark() { return {} as Bookmark; }
  /**
     * *
     *  * List Bookmarks functionality.
     *  * @returns {any} The computed result.
     */
    async listBookmarks() { return { results: [], count: 0 }; }
  /**
     * *
     *  * Delete Bookmark functionality.
     *  * @returns {any} The computed result.
     */
    async deleteBookmark() { }

  /**
     * *
     *  * Send Message functionality.
     *  * @param {string} id - The id parameter.
     *  * @param {string} text - The text parameter.
     *  * @returns {any} The computed result.
     */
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

  /**
     * *
     *  * Report Discrepancy functionality.
     *  * @param {any} _data - The _data parameter.
     *  * @returns {any} The computed result.
     */
    async reportDiscrepancy(_data: any) { return { status: 'mock' }; }
  /**
     * *
     *  * Get Discrepancy By Id functionality.
     *  * @param {string} _id - The _id parameter.
     *  * @returns {any} The computed result.
     */
    async getDiscrepancyById(_id: string) { return null; }
  /**
     * *
     *  * Get Discrepancies functionality.
     *  * @param {any} _params - The _params parameter.
     *  * @returns {any} The computed result.
     */
    async getDiscrepancies(_params: any = {}) { return { results: [], count: 0 }; }
  /**
     * *
     *  * Update Discrepancy functionality.
     *  * @param {string} _id - The _id parameter.
     *  * @param {any} _data - The _data parameter.
     *  * @returns {any} The computed result.
     */
    async updateDiscrepancy(_id: string, _data: any) { return { status: 'mock' }; }

  // Notifications
  /**
     * *
     *  * Get Notifications functionality.
     *  * @param {number} _limit - The _limit parameter.
     *  * @param {number} _offset - The _offset parameter.
     *  * @returns {any} The computed result.
     */
    async getNotifications(_limit: number = 50, _offset: number = 0) { return { results: [], count: 0 }; }
  /**
     * *
     *  * Mark Notification Read functionality.
     *  * @param {string} _id - The _id parameter.
     *  * @returns {any} The computed result.
     */
    async markNotificationRead(_id: string) { return { status: 'mock' }; }

  // Other missing methods
  /**
     * *
     *  * Get Field Assist Work Orders functionality.
     *  * @param {number} _userId - The _userId parameter.
     *  * @returns {any} The computed result.
     */
    async getFieldAssistWorkOrders(_userId: number) { return { count: 0, work_orders: [] }; }
  /**
     * *
     *  * Get Field Assist Equipment functionality.
     *  * @param {string} _workOrderId - The _workOrderId parameter.
     *  * @returns {any} The computed result.
     */
    async getFieldAssistEquipment(_workOrderId: string) { return {} as any; }
  /**
     * *
     *  * Get Work Order History functionality.
     *  * @param {string} _workOrderId - The _workOrderId parameter.
     *  * @returns {any} The computed result.
     */
    async getWorkOrderHistory(_workOrderId: string) { return {}; }
  /**
     * *
     *  * Ingest Historical Job functionality.
     *  * @param {string} _sessionId - The _sessionId parameter.
     *  * @param {Record<string, any>} _payload - The _payload parameter.
     *  * @returns {any} The computed result.
     */
    async ingestHistoricalJob(_sessionId: string, _payload: Record<string, any>) { return {}; }
  /**
     * *
     *  * List Work Orders functionality.
     *  * @param {any} _params - The _params parameter.
     *  * @returns {any} The computed result.
     */
    async listWorkOrders(_params: any = {}) { return { results: [], count: 0 }; }
  /**
     * *
     *  * Update Work Order Status functionality.
     *  * @param {string} _workOrderId - The _workOrderId parameter.
     *  * @param {string} _status - The _status parameter.
     *  * @returns {any} The computed result.
     */
    async updateWorkOrderStatus(_workOrderId: string, _status: string) { return {} as any; }
  /**
     * *
     *  * Get Document View Url functionality.
     *  * @param {string} _id - The _id parameter.
     *  * @returns {any} The computed result.
     */
    async getDocumentViewUrl(_id: string) { return '#'; }
  /**
     * *
     *  * Upload Files functionality.
     *  * @param {File[]} _files - The _files parameter.
     *  * @returns {any} The computed result.
     */
    async uploadFiles(_files: File[]) { return []; }
  /**
     * *
     *  * Get Documents functionality.
     *  * @returns {any} The computed result.
     */
    async getDocuments() { return []; }
  /**
     * *
     *  * Delete Document functionality.
     *  * @param {string} _id - The _id parameter.
     *  * @returns {any} The computed result.
     */
    async deleteDocument(_id: string) { }
  /**
     * *
     *  * Update Document functionality.
     *  * @param {string} _id - The _id parameter.
     *  * @param {Partial<Document>} _updates - The _updates parameter.
     *  * @returns {any} The computed result.
     */
    async updateDocument(_id: string, _updates: Partial<Document>) { return {} as any; }
  /**
     * *
     *  * Submit Feedback functionality.
     *  * @param {string} _msgId - The _msgId parameter.
     *  * @param {'positive' | 'negative'} _rating - The _rating parameter.
     *  * @param {string} _reason - The _reason parameter.
     *  * @returns {any} The computed result.
     */
    async submitFeedback(_msgId: string, _rating: 'positive' | 'negative', _reason?: string) { return; }

  /**
     * *
     *  * Wait functionality.
     *  * @param {number} ms - The ms parameter.
     *  * @returns {any} The computed result.
     */
    wait(ms: number) {
    return new Promise(resolve => setTimeout(resolve, ms));
  }
}

export const api = USE_MOCK_API ? new MockApiClient() : new RealApiClient();
