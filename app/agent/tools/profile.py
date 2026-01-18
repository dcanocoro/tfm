from __future__ import annotations
import json
from typing import Any, Dict

from app.agent.llm_client.llm_client import LLMClient

_PROFILE_SYSTEM = """
You are an expert financial advisor assistant.
Extract an investor profile from the user's text.
Return ONLY a JSON object with these fields:

{
  "risk_level": "low|medium|high",
  "time_horizon_years": number,
  "liquidity_needs": "low|medium|high",
  "objectives": [string],
  "constraints": [string],
  "preferred_sectors": [string],
  "experience_level": "beginner|intermediate|advanced",
  "notes": string
}

Be conservative: if unknown, infer minimally and explain in "notes".
"""

def parse_investor_profile(user_text: str) -> Dict[str, Any]:
    """
    LLM tool. Turns free text into a structured investor profile.
    """
    llm = LLMClient()
    msgs = [
        {"role": "system", "content": _PROFILE_SYSTEM},
        {"role": "user", "content": user_text},
    ]
    resp = llm.chat(msgs, response_format={"type": "json_object"})
    content = getattr(resp["message"], "content", "").strip()
    return json.loads(content)
