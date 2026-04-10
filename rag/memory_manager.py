import re
from langchain.memory import ConversationSummaryBufferMemory
from metadata.chat import get_session_context
from langchain.schema import HumanMessage, AIMessage, SystemMessage
from llm.grok_client import ask_grok
from metadata.chat import (
    get_session_summary,
    update_session_summary,
    update_session_context,   # NEW
    get_last_messages,
)
from api.logger import get_logger

logger = get_logger("rag.memory_manager")

memory_cache: dict = {}

_CITATION_RE = re.compile(r"\s*\[\d+\]", re.IGNORECASE)


class MemoryManager:

    def __init__(self, llm):
        """Initialize the memory manager with an LLM adapter."""
        self.llm = llm

    def build_memory(self, session_id: str) -> ConversationSummaryBufferMemory:
        """
        Cache hit  → return RAM object directly.
        Cache miss → restore from DB: summary into buffer + replay messages.
        """
        if session_id in memory_cache:
            return memory_cache[session_id]

        logger.info(f"Cold-building memory from DB for session={session_id}")

        memory = ConversationSummaryBufferMemory(
            llm=self.llm,
            max_token_limit=2000,
            return_messages=True,
            memory_key="history",
        )

        # Restore LLM summary first (covers messages older than last 20)
        stored_summary = get_session_summary(session_id)
        if stored_summary:
            memory.moving_summary_buffer = stored_summary
            logger.info(f"Restored LLM summary for session={session_id}")

        # Replay last 20 raw messages on top of the summary
        recent_messages = get_last_messages(session_id, limit=20)
        for msg in recent_messages:
            if msg["role"] == "user":
                memory.chat_memory.add_message(HumanMessage(content=msg["content"]))
            elif msg["role"] == "assistant":
                memory.chat_memory.add_message(AIMessage(content=msg["content"]))

        memory_cache[session_id] = memory
        return memory

    def get_memory_context(self, session_id: str) -> str:
        """
        Returns formatted context string for RAG prompt injection.
        Includes [Previous Summary] if exists + recent messages.
        """
        memory = self.build_memory(session_id)
        variables = memory.load_memory_variables({})
        messages = variables.get("history", [])

        history_text = ""
        for msg in messages:
            if msg.type == "system":
                history_text += f"[Previous Summary]: {msg.content}\n"
            elif msg.type == "human":
                history_text += f"User: {msg.content}\n"
            elif msg.type == "ai":
                history_text += f"Assistant: {msg.content}\n"

        return history_text.strip()

    def update_memory(self, session_id: str, role: str, content: str):
        """
        Add message to RAM memory.
        After every assistant message:
          - prune() → generates LLM summary if token limit exceeded → persisted to summary column
          - Always force LLM summary for short sessions too → persisted to summary column
          - Always build raw context string → persisted to context column
        """
        memory = self.build_memory(session_id)

        if role == "user":
            memory.chat_memory.add_message(HumanMessage(content=content))

        elif role == "assistant":
            memory.chat_memory.add_message(AIMessage(content=content))

            # Step 1: trigger LangChain summarization if token limit exceeded
            try:
                memory.prune()
            except Exception as e:
                logger.warning(f"prune() failed for session={session_id}: {e}")

            # Step 2: persist summary column (LLM-generated or forced)
            self._persist_summary(session_id, memory)

            # Step 3: ALWAYS persist context column (raw messages, always up to date)
            self._persist_context(session_id, memory)

    def _persist_summary(self, session_id: str, memory: ConversationSummaryBufferMemory):
        """
        Writes to chat_sessions.summary column.

        Case A — token limit exceeded: prune() already generated summary
                  → store it directly.
        Case B — session too short: force our own LLM summary call
                  → store that instead of raw message dump.

        Summary column always contains clean LLM-generated text, never raw messages.
        """
        

        summary = (memory.moving_summary_buffer or "").strip()

        if summary:
            # Case A: real prune()-generated summary
            update_session_summary(session_id, summary)
            logger.info(f"Persisted prune() summary for session={session_id}")
            return

        # Case B: force LLM summarization for short sessions
        raw_messages = memory.chat_memory.messages
        if not raw_messages or len(raw_messages) < 2:
            return  # nothing to summarize yet (only 1 message)

        # Build clean transcript — strip citation markers from assistant answers
        lines = []
        for msg in raw_messages:
            if isinstance(msg, HumanMessage):
                lines.append(f"Human: {msg.content.strip()}")
            elif isinstance(msg, AIMessage):
                clean = _CITATION_RE.sub("", msg.content).strip()
                if len(clean) > 400:
                    clean = clean[:400] + "..."
                lines.append(f"Assistant: {clean}")

        transcript = "\n".join(lines)

        prompt = f"""Summarize the following technical conversation in 3-5 concise sentences.
Focus on: what equipment was discussed, what questions were asked, and what key facts were established.
Do NOT include citation numbers like [1] or [2]. Be concise and factual.

Conversation:
{transcript}

Summary:"""

        try:
            generated = ask_grok(prompt=prompt, temperature=0.0, max_tokens=200)
            generated = (generated or "").strip()
            if generated:
                memory.moving_summary_buffer = generated
                update_session_summary(session_id, generated)
                logger.info(f"Persisted forced LLM summary for session={session_id}")
        except Exception as e:
            logger.warning(f"Forced summarization failed for session={session_id}: {e}")

    def _persist_context(self, session_id: str, memory: ConversationSummaryBufferMemory):
        """
        Writes to chat_sessions.context column.

        Always stores the FULL current context:
          - [Previous Summary] block if summary exists
          - All current buffer messages (user + assistant)

        This is the column used for returning user context restore.
        Updated after every assistant turn.
        """
        lines = []

        # Include existing summary at top if present
        existing_summary = (memory.moving_summary_buffer or "").strip()
        if existing_summary:
            lines.append(f"[Previous Summary]: {existing_summary}")

        # Append all current buffer messages
        for msg in memory.chat_memory.messages:
            if isinstance(msg, HumanMessage):
                lines.append(f"User: {msg.content.strip()}")
            elif isinstance(msg, AIMessage):
                # Strip citations for cleaner context storage
                clean = _CITATION_RE.sub("", msg.content).strip()
                if len(clean) > 500:
                    clean = clean[:500] + "..."
                lines.append(f"Assistant: {clean}")

        full_context = "\n".join(lines).strip()

        if full_context:
            update_session_context(session_id, full_context)
            logger.info(f"Persisted context for session={session_id} ({len(full_context)} chars)")

    def get_session_context_for_user(self, session_id: str) -> dict:
        """Called when user reopens an old session."""
        
        self.build_memory(session_id)
        ctx = get_session_context(session_id)
        if not ctx:
            return {"found": False}

        rendered_context = self.get_memory_context(session_id)

        return {
            "found":            True,
            "session_id":       ctx["session_id"],
            "title":            ctx["title"],
            "summary":          ctx["summary"],
            "context":          ctx["context"],
            "rendered_context": rendered_context,
            "messages":         ctx["messages"],
            "created_at":       ctx["created_at"],
            "updated_at":       ctx["updated_at"],
        }

    def evict(self, session_id: str):
        """Evict a session from the in-memory cache."""
        memory_cache.pop(session_id, None)
        logger.info(f"Evicted RAM cache for session={session_id}")
