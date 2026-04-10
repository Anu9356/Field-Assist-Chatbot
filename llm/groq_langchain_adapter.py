from langchain_core.language_models.llms import LLM
from typing import Optional, List
from llm.grok_client import ask_grok


class GroqLangChainAdapter(LLM):

    @property
    def _llm_type(self) -> str:
        """Return adapter type identifier for LangChain."""
        return "groq"

    def _call(
        self,
        prompt: str,
        stop: Optional[List[str]] = None,
    ) -> str:
        """Execute a prompt against Groq via ask_grok."""

        response = ask_grok(
            prompt=prompt,
            temperature=0,
            max_tokens=200
        )

        return response
