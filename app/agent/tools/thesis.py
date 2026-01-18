from __future__ import annotations
import json
from typing import Any, Dict, Optional

from app.agent.llm_client.llm_client import LLMClient

_THESIS_SYSTEM = """
You are an investment copilot.
Produce a structured investment thesis with:
- Summary
- Assumptions
- Catalysts
- Risks
- What would change your mind
- Entry criteria
- Exit criteria
- Suggested analysis next steps (data to fetch, metrics to compute)

Be explicit and avoid making up financial facts.
"""

def generate_investment_thesis(
    investor_profile_json: str,
    objective: str,
    constraints: str = "",
    universe: str = "listed equities",
) -> str:
    """
    LLM tool. Builds an investment thesis aligned with investor profile and goal.
    """
    llm = LLMClient()
    msgs = [
        {"role": "system", "content": _THESIS_SYSTEM},
        {"role": "user", "content": f"Investor profile (json): {investor_profile_json}\nObjective: {objective}\nConstraints: {constraints}\nUniverse: {universe}"},
    ]
    resp = llm.chat(msgs)
    return getattr(resp["message"], "content", "") or ""
