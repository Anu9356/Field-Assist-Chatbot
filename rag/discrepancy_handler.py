import logging
from typing import Dict, Any, Optional
from llm.grok_client import ask_grok_json
from retrieval.retriever import hybrid_retrieve
from api.logger import get_logger

logger = get_logger("rag.discrepancy_handler")

def analyze_discrepancy(
    description: str,
    reality_details: str = None,
    plan_details: str = None,
    session_id: str = None
) -> Dict[str, Any]:
    """
    Analyze a reported discrepancy between plans and reality.
    Uses RAG to find relevant context and LLM to provide guidance.
    """
    # 1. Retrieve relevant context
    query = f"{description} {reality_details or ''} {plan_details or ''}"
    candidates = hybrid_retrieve(query=query, limit=10)
    
    context_parts = []
    for i, ch in enumerate(candidates, 1):
        payload = ch.get("payload") or {}
        text = payload.get("text") or ""
        doc_name = payload.get("document_name") or "Unknown"
        page = payload.get("page_number")
        context_parts.append(f"[{i}] SOURCE: {doc_name} (Page {page})\n{text}")
    
    context = "\n\n".join(context_parts)
    
    # 2. Analyze with LLM
    prompt = f"""
    You are a senior field engineer assisting a technician.
    A technician has reported a discrepancy between the technical plan and the actual field conditions.
    
    REPORTED ISSUE:
    Description: {description}
    Reality (Field Observation): {reality_details or 'Not specified'}
    Plan (Document Specification): {plan_details or 'Not specified'}
    
    RELEVANT CONTEXT FROM MANUALS:
    {context}
    
    TASK:
    1. Analyze the discrepancy based on the manuals.
    2. Provide clear guidance to the technician.
    3. Decide if this MUST be escalated to a human engineer (true if safety risk or unclear specs).
    4. Set priority: "Low", "Normal", "High", "Critical".
    
    RETURN ONLY A JSON OBJECT:
    {{
        "analysis": "Technical explanation of the mismatch",
        "guidance": "Clear instructions on what to do next",
        "should_escalate": true/false,
        "priority": "Normal"
    }}
    """.strip()
    
    try:
        result = ask_grok_json(prompt)
        logger.info("Discrepancy analyzed successfully", extra={"should_escalate": result.get("should_escalate")})
        return result
    except Exception as e:
        logger.error("Failed to analyze discrepancy", extra={"error": str(e)})
        return {
            "analysis": "Error during AI analysis.",
            "guidance": "Please escalate this to an engineer immediately as the automated analysis failed.",
            "should_escalate": True,
            "priority": "High"
        }
