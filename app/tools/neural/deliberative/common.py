from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from tavily import TavilyClient

from app.tools.neural.context import ToolContext
from app.utils.config import settings


def clamp(value: float, lower: float = 0.0, upper: float = 1.0) -> float:
    return max(lower, min(upper, float(value)))


def llm_json(
    messages: List[Dict[str, str]],
    ctx: Optional[ToolContext] = None,
) -> Dict[str, Any]:
    llm = ctx.llm_client if ctx and ctx.llm_client else None
    if llm is None:
        raise RuntimeError("Deliberative tool requires a configured llm_client.")
    response = llm.chat(messages, response_format={"type": "json_object"})
    message = response.get("message")
    content = getattr(message, "content", None)
    if content is None and isinstance(message, dict):
        content = message.get("content")
    if not content:
        raise ValueError("LLM returned empty JSON content.")
    try:
        value = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ValueError("LLM returned invalid JSON content.") from exc
    if not isinstance(value, dict):
        raise ValueError("LLM response must be a JSON object.")
    return value


def web_search(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    api_key = settings.TAVILY_API_KEY
    if not api_key:
        raise RuntimeError("Deliberative web search requires TAVILY_API_KEY.")
    client = TavilyClient(api_key=api_key)
    response = client.search(
        query=query,
        search_depth="advanced",
        max_results=max(1, min(int(max_results), 10)),
        include_raw_content=False,
    )
    items = [
        {
            "title": item.get("title"),
            "url": item.get("url"),
            "content": item.get("content"),
            "score": float(item.get("score") or 0.0),
        }
        for item in response.get("results", [])
    ]
    if not items:
        raise RuntimeError(f"No web results found for query: {query}")
    return items


def parse_json_list(raw: str | None) -> List[Dict[str, Any]]:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except Exception:
        return []
    return value if isinstance(value, list) else []
