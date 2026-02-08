from __future__ import annotations
from typing import Any, Dict

from app.agent.llm_client.llm_client import LLMClient

_STRATEGY_SYSTEM = """
You are a Quantitative Strategist.
Your goal represents the "Translation Layer" of a neuro-symbolic system.
You must bridge the gap between abstract investor profiles (e.g., "High Risk", "Tech focus") 
and concrete screening parameters (e.g., "max_pe=25.0", "min_market_cap=10000000").

Input: A JSON summary of an Investor Profile.
Output: A JSON object with the following STRICT schema:
{
    "max_pe": <float or null>,
    "min_market_cap": <float or null>,
    "sector": <string or null>,
    "rationale": <string>
}

Rules:
1. Translate "High Risk" to looser constraints (higher P/E, lower Min Cap).
2. Translate "Low Risk" to tighter constraints (lower P/E, higher Min Cap).
3. If a sector is mentioned, extract it. If multiple, pick the most dominant one or null if too broad.
4. "rationale" should explain why you chose these numbers based on the profile.
"""

def create_quant_strategy(profile_json: str) -> Dict[str, Any]:
    """
    LLM Tool. Translates an abstract investor profile into a concrete quantitative strategy.
    
    Args:
        profile_json (str): A JSON string representing the investor profile (risk, horizon, etc.)
        
    Returns:
        Dict[str, Any]: A dictionary containing 'max_pe', 'min_market_cap', 'sector', and 'rationale'.
    """
    llm = LLMClient()
    msgs = [
        {"role": "system", "content": _STRATEGY_SYSTEM},
        {"role": "user", "content": f"Profile: {profile_json}"},
    ]
    
    # We expect a JSON response. 
    # In a production system, we might use structured outputs or tools for strict JSON enforcement.
    # For now, we rely on the system prompt and generic JSON parsing if the LLM client supports it,
    # or we just get the dict back if the client handles it. 
    # Assuming llm.chat returns a response object where .message.content is the string.
    
    # For robust parsing, we'll ask for JSON mode if supported, or just parse the string.
    # Here assuming the LLMClient or the model is smart enough to return JSON code block or raw JSON.
    
    # Let's try to enforce JSON format in the prompt if not implicit.
    msgs[-1]["content"] += "\nReturn ONLY valid JSON."
    
    resp = llm.chat(msgs)
    content = getattr(resp["message"], "content", "") or ""
    
    # Basic cleanup to handle markdown code blocks if present
    content = content.replace("```json", "").replace("```", "").strip()
    
    import json
    try:
        data = json.loads(content)
        # Ensure keys exist
        return {
            "max_pe": data.get("max_pe"),
            "min_market_cap": data.get("min_market_cap"),
            "sector": data.get("sector"),
            "rationale": data.get("rationale", "No rationale provided.")
        }
    except json.JSONDecodeError:
        # Fallback default strategy if parsing fails
        return {
            "max_pe": 50.0,
            "min_market_cap": 100000000.0,
            "sector": None,
            "rationale": f"Failed to parse strategy from LLM. Using defaults. Raw: {content[:50]}"
        }
