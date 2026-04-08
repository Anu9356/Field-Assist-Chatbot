// --- Domain Entities ---

// EPIC-04: Visual / Diagram retrieval types
export interface VisualResult {
  presigned_url: string;
  download_url: string;
  doc_name: string;
  page_number: number;
  diagram_types: string[];
  equipment_tags: string[];
  citation: string;
  section_title?: string;
  open_new_tab?: boolean;
}

export interface VisualResponse {
  results: VisualResult[];
  suggestions: VisualResult[];
  needs_clarification: boolean;
  clarification_question: string | null;
}

export interface ComparisonDiff {
  attribute: string;
  model_a_value: string;
  model_b_value: string;
  severity: 'info' | 'warning' | 'critical';
}

export interface ComparisonResponse {
  model_a_name: string;
  model_b_name: string;
  differences: ComparisonDiff[];
  compatibility_verdict: string;
}


export interface Citation {
  id: string;
  doc_name: string;
  page_number: number;
  section?: string;
  preview_text: string;
  file_url: any;
}

export interface Conflict {
  id: string;
  description: string;
  source_a: string;
  source_b: string;
  severity: 'warning' | 'critical';
}

export interface Message {
  id: string;
  server_id?: string;
  role: 'user' | 'ai';
  content: string;
  timestamp: string; // APIs usually return strings (ISO format)
  citations?: Citation[];
  conflicts?: Conflict[];
  confidence_score?: number;
  confidence_reason?: string;
  suggestions?: string[];
  is_error?: boolean;
  feedback?: 'positive' | 'negative' | null;
  analysis?: string;
  bookmarked?: boolean;
  bookmark_id?: string;
  visual?: VisualResponse | null; // EPIC-04: diagram retrieval
  comparison?: ComparisonResponse | null; // Equipment comparison feature
}

export interface ChatSession {
  id: string;
  title: string;
  created_at: string; // ISO String
  status?: string | null;
  work_order_id?: string | null;
}

export interface Bookmark {
  bookmark_id: string;
  session_id: string;
  session_title?: string;
  message_id: string;
  message_created_at?: string;
  bookmarked_at?: string;
  summary: string;
  deep_link: string;
}

export interface SearchResult {
  message_id: string;
  session_id: string;
  session_title?: string;
  role: 'user' | 'ai';
  content: string;
  created_at: string;
  summary: string;
  deep_link: string;
}

export interface Document {
  file_url: any;
  id: string;
  name: string;
  type: string;
  size: string;
  uploaded_at: string;
  status: 'Indexing' | 'Ready' | 'Processing' | 'Failed' | 'Indexed';
  tags?: string[];
  description?: string;
}

// --- API Request/Response Shapes ---

export interface ChatRequest {
  session_id: string;
  message: string;
}

export interface ChatResponse {
  message: Message;
}

export interface FeedbackRequest {
  message_id: string;
  rating: 'positive' | 'negative';
  reason?: string;
}

export interface WorkOrder {
  work_order_id: string;
  title: string;
  description?: string;
  status: string;
  location?: string;
  assigned_to?: string;
  created_at: string;
}

export interface AppNotification {
  id: string;
  recipient_id?: number | null;
  recipient_role?: string | null;
  message: string;
  discrepancy_id?: string | null;
  is_read: boolean;
  created_at: string;
  
  // Enriched fields from discrepancy join
  work_order_id?: string | null;
  equipment_id?: string | null;
  technician_name?: string | null;
  discrepancy_priority?: string | null;
  discrepancy_description?: string | null;
}

