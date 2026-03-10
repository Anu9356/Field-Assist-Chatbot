from langchain.memory import ConversationSummaryBufferMemory
from langchain.schema import HumanMessage, AIMessage

from metadata.chat import get_full_chat_history

memory_cache = {}

class MemoryManager:

    

    def __init__(self, llm):
        """
        LLM is required because summary buffer memory
        uses the model to summarize older messages.
        """
        self.llm = llm

    def build_memory(self, session_id: str):

        # Return cached memory if available
        if session_id in memory_cache:
            return memory_cache[session_id]

        messages = get_full_chat_history(session_id)

        memory = ConversationSummaryBufferMemory(
            llm=self.llm,
            max_token_limit=2000,
            return_messages=True,
            memory_key="history"
        )

        for msg in messages:

            role = msg["role"]
            content = msg["content"]

            if role == "user":
                memory.chat_memory.add_message(
                    HumanMessage(content=content)
                )

            elif role == "assistant":
                memory.chat_memory.add_message(
                    AIMessage(content=content)
                )

        # Store in cache
        memory_cache[session_id] = memory

        return memory
     
    def get_memory_context(self, session_id: str):
        """
        Returns summarized conversation history
        that can be injected into the RAG prompt.
        """

        memory = self.build_memory(session_id)

        variables = memory.load_memory_variables({})
        messages = variables.get("history", [])

        history_text = ""

        for msg in messages:
            if msg.type == "human":
                history_text += f"User: {msg.content}\n"
            elif msg.type == "ai":
                history_text += f"Assistant: {msg.content}\n"

        return history_text.strip()
    
    def update_memory(self, session_id: str, role: str, content: str):

        memory = self.build_memory(session_id)

        if role == "user":
            memory.chat_memory.add_message(
                HumanMessage(content=content)
            )

        elif role == "assistant":
            memory.chat_memory.add_message(
                AIMessage(content=content)
            )
    