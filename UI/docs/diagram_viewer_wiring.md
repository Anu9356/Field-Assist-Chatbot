// ─────────────────────────────────────────────────────────────────
// HOW TO WIRE DiagramViewer into message_bubble.tsx
// Add these changes to:  UI/src/features/chat_components/message_bubble/message_bubble.tsx
// ─────────────────────────────────────────────────────────────────

// ── STEP 1: Add import at the top of message_bubble.tsx ──────────

import { DiagramViewer } from "../../components/DiagramViewer";

// ── STEP 2: Add state for viewer open/close ───────────────────────

const [diagramOpen, setDiagramOpen] = useState(false);

// ── STEP 3: Inside the JSX return, after the answer text block ────
// Render the trigger button + viewer when visual data is present.
// `message` is your existing message object from the chat context.

{message.visual && !message.visual.needs_clarification && (
  <>
    {/* Trigger button — shown inline below the answer */}
    <button
      onClick={() => setDiagramOpen(true)}
      className="mt-2 flex items-center gap-1 text-sm text-blue-600 hover:underline"
    >
      🗂️ View diagram
    </button>

    {/* Full-screen viewer — only mounts when open */}
    {diagramOpen && (
      <DiagramViewer
        visual={message.visual}
        onClose={() => setDiagramOpen(false)}
      />
    )}
  </>
)}

{/* Clarification prompt — shown as a plain message when no equipment ID found */}
{message.visual?.needs_clarification && (
  <p className="mt-2 text-sm text-amber-700 bg-amber-50 rounded p-2">
    {message.visual.clarification_question}
  </p>
)}


// ─────────────────────────────────────────────────────────────────
// STEP 4: Make sure the API response type includes `visual`
// In: UI/src/types/index.tsx  — add to your ChatMessage / ApiResponse type:
// ─────────────────────────────────────────────────────────────────

export interface VisualResult {
  presigned_url: string;
  download_url: string;
  doc_name: string;
  page_number: number;
  diagram_types: string[];
  equipment_tags: string[];
  citation: string;
  open_new_tab?: boolean;
}

export interface VisualResponse {
  results: VisualResult[];
  suggestions: VisualResult[];
  needs_clarification: boolean;
  clarification_question: string | null;
}

// Add to your existing ApiResponse or ChatMessage interface:
export interface ApiResponse {
  answer: string;
  citations: Citation[];
  confidence_score: number;
  confidence_label: string;
  time_taken_seconds: number;
  visual: VisualResponse | null;   // ← ADD THIS
}
