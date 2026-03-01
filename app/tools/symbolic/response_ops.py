from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

from tavily import TavilyClient

from app.llm_client.llm_client import LLMClient
from app.tools.neural.context import ToolContext


def _resolve_response_type(goal_type: Optional[str], fallback: Optional[str] = None) -> str:
    normalized = (goal_type or "").strip().lower()
    if fallback:
        return fallback
    if normalized == "explaincompany":
        return "CompanyOverview"
    return "DirectAnswer"


def _llm_generate(messages: list[dict[str, str]], ctx: Optional[ToolContext] = None) -> str:
    llm = (ctx.llm_client if ctx and ctx.llm_client else None) or LLMClient()
    response = llm.chat(messages)
    return getattr(response.get("message"), "content", "") or ""


def answer_directly(
    user_text: str,
    goal_type: Optional[str] = None,
    goal_params_json: Optional[str] = None,
    activation_summary: Optional[str] = None,
    ctx: Optional[ToolContext] = None,
) -> Dict[str, Any]:
    parsed_params: Dict[str, Any] = {}
    if goal_params_json:
        try:
            parsed_params = json.loads(goal_params_json)
        except Exception:
            parsed_params = {}
    resolved_goal_type = goal_type
    if not resolved_goal_type and parsed_params.get("goal_type"):
        resolved_goal_type = str(parsed_params["goal_type"])

    prompt = (
        "Responde de forma clara y util en espanol. "
        "Si no hay suficiente informacion factual, indica limites brevemente."
    )
    user_prompt = f"Consulta: {user_text}\nResumen de activacion: {activation_summary or 'N/A'}"
    content = _llm_generate(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": user_prompt},
        ],
        ctx=ctx,
    )
    return {
        "content": content.strip(),
        "status": "Draft",
        "response_type": _resolve_response_type(
            resolved_goal_type,
            fallback=parsed_params.get("artifact_type"),
        ),
    }


def web_search_general(
    query: str,
    activation_summary: Optional[str] = None,
    goal_params_json: Optional[str] = None,
    max_sources: int = 5,
) -> str:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return json.dumps([{"title": "No web search available", "url": "", "content": "TAVILY_API_KEY no configurada.", "score": 0.0, "query": query}], ensure_ascii=False)

    base_query = (query or "").strip()
    if activation_summary:
        base_query = f"{base_query} | {activation_summary}"
    if goal_params_json:
        try:
            params = json.loads(goal_params_json)
            ticker = params.get("ticker")
            if ticker:
                base_query = f"{base_query} | ticker:{str(ticker).upper()}"
        except Exception:
            pass
    if not base_query:
        base_query = "general information"

    try:
        client = TavilyClient(api_key=api_key)
        response = client.search(
            query=base_query,
            search_depth="advanced",
            max_results=max(1, min(int(max_sources), 10)),
            include_raw_content=False,
        )
    except Exception as exc:
        return json.dumps([{"title": "Web search error", "url": "", "content": str(exc), "score": 0.0, "query": base_query}], ensure_ascii=False)

    output = []
    for item in response.get("results", []):
        output.append(
            {
                "title": item.get("title"),
                "url": item.get("url"),
                "content": item.get("content"),
                "score": item.get("score", 0.0),
                "query": base_query,
            }
        )
    if not output:
        output = [{"title": "No results", "url": "", "content": "No se encontraron resultados web.", "score": 0.0, "query": base_query}]
    return json.dumps(output, ensure_ascii=False)


def synthesize_answer(
    user_text: str,
    goal_params_json: Optional[str] = None,
    draft_content: Optional[str] = None,
    evidence_json: Optional[str] = None,
    goal_type: Optional[str] = None,
    response_type: Optional[str] = None,
    ctx: Optional[ToolContext] = None,
) -> Dict[str, Any]:
    parsed_params: Dict[str, Any] = {}
    if goal_params_json:
        try:
            parsed_params = json.loads(goal_params_json)
        except Exception:
            parsed_params = {}
    draft = (draft_content or "").strip()
    evidence = (evidence_json or "").strip()
    system_prompt = (
        "Sintetiza una respuesta final de alta calidad en espanol. "
        "Integra el borrador y evidencia externa cuando exista. "
        "Evita inventar datos no soportados por la evidencia."
    )
    user_prompt = (
        f"Consulta del usuario:\n{user_text}\n\n"
        f"Borrador previo:\n{draft or 'N/A'}\n\n"
        f"Evidencia externa:\n{evidence or 'N/A'}"
    )
    content = _llm_generate(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        ctx=ctx,
    )
    return {
        "content": content.strip(),
        "status": "Draft",
        "response_type": _resolve_response_type(
            goal_type,
            fallback=response_type or parsed_params.get("artifact_type"),
        ),
    }


def finalize_answer(draft_content: str, response_type: Optional[str] = None) -> Dict[str, Any]:
    return {
        "content": (draft_content or "").strip(),
        "status": "Delivered",
        "response_type": response_type or "DirectAnswer",
    }

