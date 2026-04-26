from __future__ import annotations

import json
from typing import Any

from app.tools.neural.deliberative.common import web_search


def baseline_web_search(query: str, max_results: int = 3) -> str:
    """Run the same Tavily-backed search used by CogMate and return JSON text."""
    results = web_search(query, max_results=max_results)
    compact: list[dict[str, Any]] = [
        {
            "title": item.get("title"),
            "url": item.get("url"),
            "content": item.get("content"),
            "score": item.get("score"),
        }
        for item in results
    ]
    return json.dumps(compact, ensure_ascii=False)
