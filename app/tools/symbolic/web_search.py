from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from openai import OpenAI


_WEB_SEARCH_SYSTEM = """
You are a financial research extractor.
Use web search results to produce structured, grounded evidence.

Rules:
1. Do not fabricate facts, URLs, dates, or numbers.
2. Prefer recent and high-credibility sources.
3. Separate claims clearly and label each as Pro, Con, or Neutral.
4. If confidence is uncertain, lower it.
5. Return ONLY valid JSON matching the schema.
""".strip()


def _normalize_polarity(value: Any) -> str:
    v = str(value or "Neutral").strip().lower()
    if v == "pro":
        return "Pro"
    if v == "con":
        return "Con"
    return "Neutral"


def _normalize_confidence(value: Any) -> float:
    try:
        x = float(value)
    except (TypeError, ValueError):
        return 0.5
    if x < 0:
        return 0.0
    if x > 1:
        return 1.0
    return x


def _stable_id(*parts: Any) -> str:
    seed = "|".join(str(p or "") for p in parts)
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]


def _extract_response_text(resp: Any) -> str:
    output_text = getattr(resp, "output_text", None)
    if output_text:
        return output_text.strip()

    output = getattr(resp, "output", None) or []
    chunks: List[str] = []
    for item in output:
        content = getattr(item, "content", None) or []
        for entry in content:
            text = getattr(entry, "text", None)
            if text:
                chunks.append(text)
    return "\n".join(chunks).strip()


def _safe_json_loads(text: str) -> Dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.replace("```json", "").replace("```", "").strip()

    return json.loads(cleaned)


def _to_knowledge_records(structured: Dict[str, Any], ticker: Optional[str]) -> List[Dict[str, Any]]:
    entity = structured.get("entity") or ticker or "UnknownEntity"
    sources = structured.get("sources") or []
    records: List[Dict[str, Any]] = []

    for idx, src in enumerate(sources):
        title = src.get("title")
        url = src.get("url")
        published_at = src.get("published_at")
        summary = src.get("summary")
        source_id = src.get("id") or _stable_id(entity, idx, url, title)
        claims = src.get("claims") or []
        if not claims and summary:
            claims = [
                {
                    "text": summary,
                    "polarity": "Neutral",
                    "confidence": 0.3,
                    "evidence_excerpt": summary,
                }
            ]

        for cidx, claim in enumerate(claims):
            claim_text = (claim.get("text") or "").strip()
            if not claim_text:
                continue

            evidence_excerpt = claim.get("evidence_excerpt") or summary or claim_text
            claim_id = claim.get("id") or _stable_id(entity, source_id, cidx, claim_text)
            evidence_id = _stable_id(claim_id, "evidence")

            records.append(
                {
                    "id": claim_id,
                    "ticker": ticker,
                    "entity": entity,
                    "claim_text": claim_text,
                    "polarity": _normalize_polarity(claim.get("polarity")),
                    "confidence": _normalize_confidence(claim.get("confidence")),
                    "evidence": {
                        "id": evidence_id,
                        "evidence_type": "WebSearch",
                        "evidence_excerpt": evidence_excerpt,
                        "source": {
                            "id": source_id,
                            "source_type": "News",
                            "title": title,
                            "url": url,
                            "published_at": published_at,
                        },
                    },
                }
            )

    if not records:
        return _error_record(
            ticker=ticker,
            reason="Web search returned no structured claims for the requested entity.",
        )

    return records


def _error_record(ticker: Optional[str], reason: str) -> List[Dict[str, Any]]:
    now_iso = datetime.now(timezone.utc).isoformat()
    claim_id = _stable_id("web_search_error", ticker, reason)
    return [
        {
            "id": claim_id,
            "ticker": ticker,
            "entity": ticker or "UnknownEntity",
            "claim_text": "Web search execution failed; no external evidence was added.",
            "polarity": "Neutral",
            "confidence": 0.0,
            "evidence": {
                "id": _stable_id(claim_id, "evidence"),
                "evidence_type": "WebSearch",
                "evidence_excerpt": reason[:500],
                "source": {
                    "id": _stable_id(claim_id, "source"),
                    "source_type": "News",
                    "title": "Web search error",
                    "url": None,
                    "published_at": now_iso,
                },
            },
        }
    ]


def web_search_company(
    ticker: Optional[str] = None,
    company_name: Optional[str] = None,
    sector: Optional[str] = None,
    country: Optional[str] = None,
    macro_topic: Optional[str] = None,
    max_sources: int = 5,
    max_claims_per_source: int = 2,
    model: str = "gpt-4o-mini",
) -> List[Dict[str, Any]]:
    """
    OpenAI Web Search operator tool.

    Returns canonical records ready for semantic lifting:
    Claim -> supportedBy EvidenceItem -> sourceReference NewsItem
    """
    query_parts = [
        ("ticker", ticker),
        ("company", company_name),
        ("sector", sector),
        ("country", country),
        ("macro", macro_topic),
    ]
    filtered_parts = [f"{k}: {v}" for k, v in query_parts if v]

    if not filtered_parts:
        return [
            {
                "id": _stable_id("websearch", "missing_query"),
                "ticker": ticker,
                "entity": "UnknownEntity",
                "claim_text": "Web search skipped: no query arguments were provided.",
                "polarity": "Neutral",
                "confidence": 0.0,
                "evidence": {
                    "id": _stable_id("missing_query", "evidence"),
                    "evidence_type": "WebSearch",
                    "evidence_excerpt": "No ticker/company/sector/country/macro_topic was available.",
                    "source": {
                        "id": _stable_id("missing_query", "source"),
                        "source_type": "News",
                        "title": "No source",
                        "url": None,
                        "published_at": datetime.now(timezone.utc).isoformat(),
                    },
                },
            }
        ]

    today_iso = datetime.now(timezone.utc).date().isoformat()
    user_prompt = (
        "Search the web for current, decision-relevant information for:\n"
        f"{'; '.join(filtered_parts)}\n\n"
        f"Reference date: {today_iso}. Prioritize recent items when possible.\n"
        "Return strictly this JSON schema:\n"
        "{\n"
        '  "entity": "string",\n'
        '  "sources": [\n'
        "    {\n"
        '      "id": "string",\n'
        '      "title": "string",\n'
        '      "url": "string",\n'
        '      "published_at": "string or null",\n'
        '      "summary": "string",\n'
        '      "claims": [\n'
        "        {\n"
        '          "id": "string",\n'
        '          "text": "string",\n'
        '          "polarity": "Pro|Con|Neutral",\n'
        '          "confidence": 0.0,\n'
        '          "evidence_excerpt": "string"\n'
        "        }\n"
        "      ]\n"
        "    }\n"
        "  ]\n"
        "}\n"
        f"Use at most {max_sources} sources and at most {max_claims_per_source} claims per source."
    )

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return _error_record(ticker=ticker, reason="OPENAI_API_KEY is not configured.")

    client = OpenAI(api_key=api_key, timeout=60)
    try:
        response = client.responses.create(
            model=model,
            input=[
                {"role": "system", "content": _WEB_SEARCH_SYSTEM},
                {"role": "user", "content": user_prompt},
            ],
            tools=[{"type": "web_search_preview"}],
            temperature=0,
        )
        raw_text = _extract_response_text(response)
        structured = _safe_json_loads(raw_text)
        return _to_knowledge_records(structured, ticker=ticker)
    except Exception as exc:
        return _error_record(ticker=ticker, reason=str(exc))


def _build_cli() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Run OpenAI web search tool for company intelligence")
    p.add_argument("--ticker", default=None)
    p.add_argument("--company-name", default=None)
    p.add_argument("--sector", default=None)
    p.add_argument("--country", default=None)
    p.add_argument("--macro-topic", default=None)
    p.add_argument("--max-sources", type=int, default=5)
    p.add_argument("--max-claims-per-source", type=int, default=2)
    p.add_argument("--model", default="gpt-4o-mini")
    return p


def main() -> None:
    args = _build_cli().parse_args()
    result = web_search_company(
        ticker=args.ticker,
        company_name=args.company_name,
        sector=args.sector,
        country=args.country,
        macro_topic=args.macro_topic,
        max_sources=args.max_sources,
        max_claims_per_source=args.max_claims_per_source,
        model=args.model,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
