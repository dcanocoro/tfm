from __future__ import annotations
import os
from typing import Any, Dict, List, Optional
import requests
from dotenv import load_dotenv

load_dotenv()


NEWSAPI_ENDPOINT = "https://newsapi.org/v2/everything"

def search_market_news(query: str, max_results: int = 5, language: str = "en") -> List[Dict[str, Any]]:
    """
    Web research tool (optional). Uses NewsAPI if NEWSAPI_KEY is set.
    Returns a list of {title, source, publishedAt, description, url}.
    """
    api_key = os.getenv("NEWSAPI_KEY")
    if not api_key:
        return [{"error": "NEWSAPI_KEY not set. Configure env var to enable news search."}]

    params = {
        "q": query,
        "pageSize": max_results,
        "language": language,
        "sortBy": "publishedAt",
        "apiKey": api_key,
    }
    r = requests.get(NEWSAPI_ENDPOINT, params=params, timeout=10)
    r.raise_for_status()
    data = r.json()

    out: List[Dict[str, Any]] = []
    for a in data.get("articles", [])[:max_results]:
        out.append({
            "title": a.get("title"),
            "source": (a.get("source") or {}).get("name"),
            "publishedAt": a.get("publishedAt"),
            "description": a.get("description"),
            "url": a.get("url"),
        })
    return out
