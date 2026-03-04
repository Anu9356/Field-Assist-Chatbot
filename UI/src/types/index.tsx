// --- Domain Entities ---

export interface Citation {
  id: string;
  doc_name: string;
  page_number: number;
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
  role: 'user' | 'ai';
  content: string;
  timestamp: string; // APIs usually return strings (ISO format)
  citations?: Citation[];
  conflicts?: Conflict[];
  confidence_score?: number;
  suggestions?: string[];
  is_error?: boolean;
  feedback?: 'positive' | 'negative' | null;
  analysis?: string;
}

export interface ChatSession {
  id: string;
  title: string;
  created_at: string; // ISO String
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