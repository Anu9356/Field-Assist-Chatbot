from retrieval.retriever import retrieve
from retrieval.reranker import rerank
from llm.grok_client import ask_grok
from rag.citation_formatter import format_citations

def rag_answer(query: str):
    results = retrieve(query)
    ranked = rerank(results)

    context = "\n".join(
        [f"{r.payload['document']} (page {r.payload['page']})" for r in ranked]
    )

    prompt = f"""
Answer ONLY from the context below.

Context:
{context}

Question:
{query}
"""

    answer = ask_grok(prompt)
    citations = format_citations(ranked)

    return {
        "answer": answer,
        "citations": citations
    }
