from __future__ import annotations
from typing import Literal
from app.agent.llm_client.llm_client import LLMClient

def explain_financial_concept(concept: str, level: Literal["beginner","intermediate","advanced"] = "beginner") -> str:
    """
    Explains a financial concept at the requested level with examples.
    """
    llm = LLMClient()
    msgs = [
        {"role": "system", "content": "You are a finance teacher. Be clear, correct, and practical."},
        {"role": "user", "content": f"Explain '{concept}' for level={level}. Include 1 example and 1 common mistake."},
    ]
    resp = llm.chat(msgs)
    return getattr(resp["message"], "content", "") or ""
