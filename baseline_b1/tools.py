from __future__ import annotations

import json
import time
from typing import Any

from tavily import TavilyClient

from app.utils.config import settings
from app.utils.logging.logger import get_logger

from .metrics import B1MetricsCollector

logger = get_logger(__name__)


def _preview(value: str, max_chars: int = 300) -> str:
    return value if len(value) <= max_chars else value[: max_chars - 3] + "..."


def tavily_search(query: str, max_results: int = 3) -> list[dict[str, Any]]:
    api_key = settings.TAVILY_API_KEY
    if not api_key:
        raise RuntimeError("B1 web search requires TAVILY_API_KEY.")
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


def web_search_tool(
    query: str,
    *,
    max_results: int = 3,
    collector: B1MetricsCollector | None = None,
    search_fn=tavily_search,
) -> str:
    logger.info(
        "b1_web_search_start",
        query_preview=_preview(query),
        max_results=max_results,
    )
    started = time.perf_counter()
    results = search_fn(query, max_results=max_results)
    elapsed = time.perf_counter() - started
    if collector is not None:
        collector.record_tavily_call(elapsed)
    logger.info(
        "b1_web_search_success",
        query_preview=_preview(query),
        result_count=len(results),
        latency=elapsed,
    )
    compact = [
        {
            "title": item.get("title"),
            "url": item.get("url"),
            "content": item.get("content"),
            "score": item.get("score"),
        }
        for item in results
    ]
    return json.dumps(compact, ensure_ascii=False)
