from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from tavily import TavilyClient

from app.tools.neural.context import ToolContext


def clamp(value: float, lower: float = 0.0, upper: float = 1.0) -> float:
    return max(lower, min(upper, float(value)))


def llm_json(
    messages: List[Dict[str, str]],
    ctx: Optional[ToolContext] = None,
    fallback: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    llm = ctx.llm_client if ctx and ctx.llm_client else None
    if llm is None:
        return dict(fallback or {})
    try:
        response = llm.chat(messages, response_format={"type": "json_object"})
        content = getattr(response.get("message"), "content", "") or "{}"
        return json.loads(content)
    except Exception:
        return dict(fallback or {})


def web_search(query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return [
            {
                "title": "No web search available",
                "url": "internal://no-web",
                "content": f"No external web search configured for query: {query}",
                "score": 0.8,
            }
        ]
    try:
        client = TavilyClient(api_key=api_key)
        response = client.search(
            query=query,
            search_depth="advanced",
            max_results=max(1, min(int(max_results), 10)),
            include_raw_content=False,
        )
    except Exception as exc:
        return [
            {
                "title": "Web search error",
                "url": "internal://web-error",
                "content": str(exc),
                "score": 0.0,
            }
        ]
    items = [
        {
            "title": item.get("title"),
            "url": item.get("url"),
            "content": item.get("content"),
            "score": float(item.get("score") or 0.0),
        }
        for item in response.get("results", [])
    ]
    return items or [
        {
            "title": "No results",
            "url": "internal://no-results",
            "content": f"No results found for query: {query}",
            "score": 0.0,
        }
    ]


def parse_json_list(raw: str | None) -> List[Dict[str, Any]]:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except Exception:
        return []
    return value if isinstance(value, list) else []
