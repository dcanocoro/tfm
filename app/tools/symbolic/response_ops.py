from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from tavily import TavilyClient

from app.agent.symbolic.knowledge_model import ARTIFACT_SPECS, resolve_artifact_spec
from app.llm_client.llm_client import LLMClient
from app.tools.neural.context import ToolContext


def _parse_json(value: Optional[str]) -> Dict[str, Any]:
    if not value:
        return {}
    try:
        return json.loads(value)
    except Exception:
        return {}


def _parse_sections_spec(sections_spec: Optional[str]) -> List[Dict[str, Any]]:
    if not sections_spec:
        return []
    sections: List[Dict[str, Any]] = []
    for chunk in str(sections_spec).split(" || "):
        parts = chunk.split("::")
        if len(parts) < 4:
            continue
        sec_id, label, required_raw, status = parts[0], parts[1], parts[2], parts[3]
        sections.append(
            {
                "id": sec_id.strip(),
                "label": label.strip() or sec_id.strip(),
                "required": str(required_raw).strip().lower() in {"1", "true", "yes"},
                "status": status.strip() or "pending",
            }
        )
    return sections


def _llm_generate(messages: list[dict[str, str]], ctx: Optional[ToolContext] = None, as_json: bool = False) -> str:
    llm = (ctx.llm_client if ctx and ctx.llm_client else None) or LLMClient()
    kwargs = {"response_format": {"type": "json_object"}} if as_json else {}
    response = llm.chat(messages, **kwargs)
    return getattr(response.get("message"), "content", "") or ""


def _resolve_response_type(
    goal_type: Optional[str],
    artifact_type: Optional[str] = None,
    fallback: Optional[str] = None,
) -> str:
    if fallback:
        return str(fallback)
    spec = resolve_artifact_spec(goal_type, artifact_type)
    if spec.response_type:
        return spec.response_type
    normalized_goal = (goal_type or "").strip().lower()
    if normalized_goal == "explaincompany":
        return "CompanyOverview"
    return "DirectAnswer"


def _infer_section_updates(content: str, sections: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    updates: List[Dict[str, str]] = []
    lowered = (content or "").strip().lower()
    if not lowered:
        return updates

    if len(sections) == 1 and sections[0].get("required"):
        return [{"id": str(sections[0]["id"]), "status": "filled"}]

    for section in sections:
        if not section.get("required"):
            continue
        section_id = str(section.get("id", "")).strip()
        label = str(section.get("label", "")).strip().lower()
        status = "filled" if (label and label in lowered) else "pending"
        updates.append({"id": section_id, "status": status})
    return updates


def _apply_section_updates(ctx: Optional[ToolContext], updates: List[Dict[str, str]]) -> None:
    if not ctx or not ctx.belief_base or not updates:
        return
    for item in updates:
        sec_id = str(item.get("id") or "").strip()
        status = str(item.get("status") or "").strip().lower()
        if not sec_id or status not in {"pending", "filled"}:
            continue
        safe_id = sec_id.replace('"', '\\"')
        safe_status = status.replace('"', '\\"')
        ctx.belief_base.update(
            f"""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            DELETE {{ ?sec ex:sectionStatus ?old }}
            INSERT {{ ?sec ex:sectionStatus "{safe_status}" }}
            WHERE {{
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeArtifact ?art .
                ?art ex:hasSection ?sec .
                ?sec ex:sectionId "{safe_id}" .
                OPTIONAL {{ ?sec ex:sectionStatus ?old }}
            }}
            """,
            target="workbench",
        )


def answer_directly(
    user_text: str,
    goal_type: Optional[str] = None,
    goal_params_json: Optional[str] = None,
    activation_summary: Optional[str] = None,
    artifact_type: Optional[str] = None,
    sections_spec: Optional[str] = None,
    ctx: Optional[ToolContext] = None,
) -> Dict[str, Any]:
    parsed_params = _parse_json(goal_params_json)
    resolved_goal_type = goal_type or parsed_params.get("goal_type")
    resolved_artifact = artifact_type or parsed_params.get("artifact_type")
    sections = _parse_sections_spec(sections_spec)

    prompt = (
        "Responde de forma clara y util en espanol. "
        "Si no hay suficiente informacion factual, indica limites brevemente."
    )
    user_prompt = (
        f"Consulta: {user_text}\n"
        f"Resumen de activacion: {activation_summary or 'N/A'}\n"
        f"Tipo de artefacto: {resolved_artifact or 'DirectAnswer'}"
    )
    content = _llm_generate(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": user_prompt},
        ],
        ctx=ctx,
    ).strip()

    updates = _infer_section_updates(content, sections)
    _apply_section_updates(ctx, updates)

    return {
        "content": content,
        "status": "Draft",
        "response_type": _resolve_response_type(
            resolved_goal_type,
            artifact_type=resolved_artifact,
            fallback=parsed_params.get("response_type"),
        ),
    }


def web_search_general(
    query: str,
    activation_summary: Optional[str] = None,
    goal_params_json: Optional[str] = None,
    intent_summary: Optional[str] = None,
    max_sources: int = 5,
) -> str:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return json.dumps(
            [
                {
                    "title": "No web search available",
                    "url": "",
                    "content": "TAVILY_API_KEY no configurada.",
                    "score": 0.0,
                    "query": query,
                }
            ],
            ensure_ascii=False,
        )

    base_query = (query or "").strip()
    if activation_summary:
        base_query = f"{base_query} | {activation_summary}"
    if intent_summary:
        base_query = f"{base_query} | {intent_summary}"
    if goal_params_json:
        params = _parse_json(goal_params_json)
        ticker = params.get("ticker")
        if ticker:
            base_query = f"{base_query} | ticker:{str(ticker).upper()}"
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
        return json.dumps(
            [{"title": "Web search error", "url": "", "content": str(exc), "score": 0.0, "query": base_query}],
            ensure_ascii=False,
        )

    output = [
        {
            "title": item.get("title"),
            "url": item.get("url"),
            "content": item.get("content"),
            "score": item.get("score", 0.0),
            "query": base_query,
        }
        for item in response.get("results", [])
    ]
    if not output:
        output = [{"title": "No results", "url": "", "content": "No se encontraron resultados web.", "score": 0.0, "query": base_query}]
    return json.dumps(output, ensure_ascii=False)


def web_search_focused(
    user_text: str,
    draft_content: Optional[str] = None,
    pending_sections: Optional[str] = None,
    max_sources: int = 6,
    ctx: Optional[ToolContext] = None,
) -> str:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return json.dumps([{"title": "No web search available", "url": "", "content": "TAVILY_API_KEY no configurada.", "score": 0.0}], ensure_ascii=False)

    pending = [p.strip() for p in (pending_sections or "").split(",") if p.strip()]
    query_plan_prompt = (
        "Genera consultas web enfocadas para cubrir los huecos pendientes. "
        "Devuelve JSON: {\"queries\": [\"q1\", \"q2\", \"q3\"]}."
    )
    query_plan_user = (
        f"Consulta del usuario:\n{user_text}\n\n"
        f"Borrador actual:\n{draft_content or 'N/A'}\n\n"
        f"Secciones pendientes:\n{', '.join(pending) or 'N/A'}"
    )
    queries: List[str] = []
    try:
        raw = _llm_generate(
            [
                {"role": "system", "content": query_plan_prompt},
                {"role": "user", "content": query_plan_user},
            ],
            ctx=ctx,
            as_json=True,
        )
        parsed = json.loads(raw or "{}")
        queries = [str(q).strip() for q in (parsed.get("queries") or []) if str(q).strip()]
    except Exception:
        queries = []

    if not queries:
        seed = ", ".join(pending[:2]) if pending else "contexto general"
        queries = [f"{user_text} {seed}".strip(), f"latest evidence {seed}".strip()]

    dedup: Dict[str, Dict[str, Any]] = {}
    try:
        client = TavilyClient(api_key=api_key)
        for query in queries[:3]:
            response = client.search(
                query=query,
                search_depth="advanced",
                max_results=max(1, min(int(max_sources), 10)),
                include_raw_content=False,
            )
            for item in response.get("results", []):
                url = str(item.get("url") or "")
                key = url or f"{item.get('title','')}-{query}"
                if key in dedup:
                    continue
                dedup[key] = {
                    "title": item.get("title"),
                    "url": url,
                    "content": item.get("content"),
                    "score": item.get("score", 0.0),
                    "query": query,
                }
    except Exception as exc:
        return json.dumps([{"title": "Web search focused error", "url": "", "content": str(exc), "score": 0.0}], ensure_ascii=False)

    output = list(dedup.values())
    if not output:
        output = [{"title": "No results", "url": "", "content": "No se encontraron resultados focalizados.", "score": 0.0}]
    return json.dumps(output, ensure_ascii=False)


def synthesize_answer(
    user_text: str,
    goal_params_json: Optional[str] = None,
    draft_content: Optional[str] = None,
    evidence_json: Optional[str] = None,
    goal_type: Optional[str] = None,
    response_type: Optional[str] = None,
    artifact_type: Optional[str] = None,
    sections_spec: Optional[str] = None,
    ctx: Optional[ToolContext] = None,
) -> Dict[str, Any]:
    parsed_params = _parse_json(goal_params_json)
    draft = (draft_content or "").strip()
    evidence = (evidence_json or "").strip()
    resolved_artifact = artifact_type or parsed_params.get("artifact_type")
    sections = _parse_sections_spec(sections_spec)
    required_labels = [s["label"] for s in sections if s.get("required")]

    system_prompt = (
        "Sintetiza una respuesta en espanol de alta calidad. "
        "Integra el borrador y evidencia externa cuando exista. "
        "No inventes datos no soportados."
    )
    user_prompt = (
        f"Consulta del usuario:\n{user_text}\n\n"
        f"Artefacto objetivo:\n{resolved_artifact or 'DirectAnswer'}\n"
        f"Secciones requeridas:\n{', '.join(required_labels) if required_labels else 'N/A'}\n\n"
        f"Borrador previo:\n{draft or 'N/A'}\n\n"
        f"Evidencia externa:\n{evidence or 'N/A'}"
    )
    content = _llm_generate(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        ctx=ctx,
    ).strip()

    updates = _infer_section_updates(content, sections)
    _apply_section_updates(ctx, updates)

    return {
        "content": content,
        "status": "Draft",
        "response_type": _resolve_response_type(
            goal_type,
            artifact_type=resolved_artifact,
            fallback=response_type or parsed_params.get("response_type"),
        ),
        "sections_updated": updates,
    }


def structure_response(
    draft_content: str,
    artifact_type: str,
    sections_spec: str,
    ctx: Optional[ToolContext] = None,
) -> Dict[str, Any]:
    sections = _parse_sections_spec(sections_spec)
    response_type = _resolve_response_type(None, artifact_type=artifact_type, fallback=None)
    section_labels = [s["label"] for s in sections]
    prompt = (
        "Reorganiza el contenido en secciones claras. "
        "Devuelve JSON con: content (string), section_updates (array de {id,status}). "
        "Usa status='filled' cuando la seccion ya tenga contenido suficiente."
    )
    user_prompt = (
        f"Artifact type: {artifact_type}\n"
        f"Secciones: {', '.join(section_labels) if section_labels else 'N/A'}\n\n"
        f"Contenido actual:\n{draft_content}"
    )

    content = draft_content or ""
    updates: List[Dict[str, str]] = []
    try:
        raw = _llm_generate(
            [
                {"role": "system", "content": prompt},
                {"role": "user", "content": user_prompt},
            ],
            ctx=ctx,
            as_json=True,
        )
        parsed = json.loads(raw or "{}")
        structured_content = str(parsed.get("content") or "").strip()
        if structured_content:
            content = structured_content
        for item in parsed.get("section_updates") or []:
            sec_id = str(item.get("id") or "").strip()
            status = str(item.get("status") or "").strip().lower()
            if sec_id and status in {"pending", "filled"}:
                updates.append({"id": sec_id, "status": status})
    except Exception:
        updates = []

    if not updates:
        updates = _infer_section_updates(content, sections)
    _apply_section_updates(ctx, updates)

    if sections and not any(label.lower() in content.lower() for label in section_labels):
        rebuilt: List[str] = []
        for section in sections:
            rebuilt.append(f"## {section['label']}\n{content}".strip())
            break
        if rebuilt:
            content = "\n\n".join(rebuilt)

    return {
        "content": content.strip(),
        "status": "Draft",
        "response_type": response_type,
        "sections_updated": updates,
    }


def finalize_answer(
    draft_content: str,
    response_type: Optional[str] = None,
    artifact_type: Optional[str] = None,
) -> Dict[str, Any]:
    resolved = response_type
    if not resolved and artifact_type:
        spec = ARTIFACT_SPECS.get(artifact_type) or resolve_artifact_spec(None, artifact_type)
        resolved = spec.response_type or "DirectAnswer"
    return {
        "content": (draft_content or "").strip(),
        "status": "Delivered",
        "response_type": resolved or "DirectAnswer",
    }
