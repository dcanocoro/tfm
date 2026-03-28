from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Literal, Optional

from sqlalchemy import text
from tavily import TavilyClient

from app.agent.symbolic.knowledge_model import ARTIFACT_SPECS, resolve_artifact_spec
from app.agent.symbolic.epistemic.registry import EvidenceModality, EvidenceStatus, HypothesisStatus, QuestionStatus
from app.db.session import SessionLocal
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
        if len(parts) < 3:
            continue
        sec_id, label, required_raw = parts[0], parts[1], parts[2]
        sections.append(
            {
                "id": sec_id.strip(),
                "label": label.strip() or sec_id.strip(),
                "required": str(required_raw).strip().lower() in {"1", "true", "yes"},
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


def answer_directly(
    user_text: str,
    goal_type: Optional[str] = None,
    goal_params_json: Optional[str] = None,
    activation_summary: Optional[str] = None,
    web_context: Optional[str] = None,
    artifact_type: Optional[str] = None,
    sections_spec: Optional[str] = None,
    status_override: Optional[str] = None,
    ctx: Optional[ToolContext] = None,
) -> Dict[str, Any]:
    parsed_params = _parse_json(goal_params_json)
    resolved_goal_type = goal_type or parsed_params.get("goal_type")
    resolved_artifact = artifact_type or parsed_params.get("artifact_type")
    sections = _parse_sections_spec(sections_spec)

    has_web_context = bool((web_context or "").strip())
    prompt = (
        "Responde en espanol con precision y utilidad. "
        "Prioriza evidencia factual y evita relleno."
    )
    if has_web_context:
        prompt += (
            " Debes basarte en el bloque WEB_CONTEXT como fuente principal. "
            "Si hay conflicto entre conocimiento general y WEB_CONTEXT, prioriza WEB_CONTEXT. "
            "Cita fuentes con su URL dentro de la respuesta cuando afirmes hechos. "
            "No menciones fecha de cutoff ni limites de entrenamiento cuando WEB_CONTEXT tenga datos suficientes."
        )
    else:
        prompt += " Si no hay suficiente informacion factual, indica limites brevemente."

    user_prompt = (
        f"Consulta: {user_text}\n"
        f"Resumen de activacion: {activation_summary or 'N/A'}\n"
        f"Tipo de artefacto: {resolved_artifact or 'DirectAnswer'}\n"
        f"WEB_CONTEXT:\n{web_context or 'N/A'}"
    )
    content = _llm_generate(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": user_prompt},
        ],
        ctx=ctx,
    ).strip()

    return {
        "content": content,
        "status": str(status_override or "Draft"),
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
    query: str,
    entity_hint: Optional[str] = None,
    activation_summary: Optional[str] = None,
    goal_params_json: Optional[str] = None,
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

    entity: Optional[str] = None
    if goal_params_json:
        params = _parse_json(goal_params_json)
        entity = params.get("entity") or params.get("ticker")
        if entity:
            entity = str(entity).strip()
    if not entity and entity_hint:
        entity = entity_hint.strip()

    if not entity:
        return web_search_general(
            query=query,
            activation_summary=activation_summary,
            max_sources=max_sources,
        )

    base_query = f"\"{entity}\" {(query or '').strip()}".strip()
    if activation_summary and activation_summary not in base_query:
        base_query = f"{base_query} | {activation_summary}"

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
        output = [
            {
                "title": "No results",
                "url": "",
                "content": f"No se encontraron resultados para '{entity}'.",
                "score": 0.0,
                "query": base_query,
            }
        ]
    return json.dumps(output, ensure_ascii=False)


def get_financial_statements(
    symbol: str,
    statement_type: Literal["income_statements", "balance_sheets"],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 4,
) -> str:
    if statement_type not in {"income_statements", "balance_sheets"}:
        return json.dumps(
            [
                {
                    "title": "Invalid statement type",
                    "url": "",
                    "content": f"Unsupported statement_type='{statement_type}'.",
                    "score": 0.0,
                }
            ],
            ensure_ascii=False,
        )

    date_field = "fiscal_date_ending"
    query_str = f"SELECT * FROM {statement_type} WHERE symbol = :symbol"
    params: Dict[str, Any] = {"symbol": symbol.upper()}

    if start_date:
        query_str += f" AND {date_field} >= :start_date"
        params["start_date"] = start_date
    if end_date:
        query_str += f" AND {date_field} < :end_date"
        params["end_date"] = end_date

    query_str += f" ORDER BY {date_field} DESC LIMIT :limit"
    params["limit"] = max(1, min(limit, 20))

    try:
        with SessionLocal() as session:
            result = session.execute(text(query_str), params)
            rows = [dict(row) for row in result.mappings()]

        if not rows:
            return json.dumps(
                [
                    {
                        "title": f"No {statement_type} found for {symbol}",
                        "url": f"internal://db/{statement_type}/{symbol}",
                        "content": f"No records found for symbol={symbol}.",
                        "score": 0.0,
                    }
                ],
                ensure_ascii=False,
            )

        output = []
        for row in rows:
            period = str(row.get("fiscal_date_ending", "unknown"))
            output.append(
                {
                    "title": f"{symbol} {statement_type.replace('_', ' ').title()} {period}",
                    "url": f"internal://db/{statement_type}/{symbol}/{period}",
                    "content": json.dumps(
                        {k: v for k, v in row.items() if v is not None},
                        ensure_ascii=False,
                        default=str,
                    ),
                    "score": 1.0,
                }
            )
        return json.dumps(output, ensure_ascii=False)

    except Exception as exc:
        return json.dumps(
            [
                {
                    "title": "Database query error",
                    "url": "",
                    "content": str(exc),
                    "score": 0.0,
                }
            ],
            ensure_ascii=False,
        )


def get_income_statements(
    symbol: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 4,
) -> str:
    return get_financial_statements(symbol, "income_statements", start_date, end_date, limit)


def get_balance_sheets(
    symbol: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 4,
) -> str:
    return get_financial_statements(symbol, "balance_sheets", start_date, end_date, limit)


def formulate_hypothesis_epistemic(
    question_uri: str,
    question_text: str,
    ctx: Optional[ToolContext] = None,
) -> str:
    text = f"Hypothesis: a grounded answer to '{question_text}' can be established from available evidence."
    payload = {
        "epistemic": {
            "effects": [
                {
                    "action": "create",
                    "concept_type": "EpistemicHypothesis",
                    "local_id": "h1",
                    "attributes": {
                        "content": text,
                        "confidence": 0.5,
                        "status": HypothesisStatus.OPEN.value,
                    },
                },
                {
                    "action": "link",
                    "source_ref": question_uri,
                    "predicate": "fin:addressedBy",
                    "target_ref": "h1",
                },
            ]
        },
        "narrative": text,
    }
    return json.dumps(payload, ensure_ascii=False)


def gather_evidence_epistemic(
    question_uri: str,
    question_text: str,
    hypothesis_uri: str,
    hypothesis_text: str,
    max_sources: int = 3,
    ctx: Optional[ToolContext] = None,
) -> str:
    web_json = web_search_general(query=question_text, max_sources=max_sources)
    try:
        items = json.loads(web_json)
    except Exception:
        items = []
    first = items[0] if items else {
        "title": "No results",
        "url": "",
        "content": f"No se obtuvo evidencia externa para: {question_text}",
        "score": 0.1,
    }
    payload = {
        "epistemic": {
            "effects": [
                {
                    "action": "create",
                    "concept_type": "EpistemicEvidence",
                    "local_id": "e1",
                    "attributes": {
                        "content": first.get("content") or first.get("title") or question_text,
                        "source": first.get("url") or "internal://no-source",
                        "strength": float(first.get("score") or 0.3),
                        "modality": EvidenceModality.DOCUMENT.value,
                        "status": EvidenceStatus.RAW.value,
                        "description": first.get("title") or "Web evidence",
                    },
                }
            ]
        },
        "narrative": f"Evidencia adquirida desde {first.get('url') or 'fuente no disponible'}.",
    }
    return json.dumps(payload, ensure_ascii=False)


def evaluate_evidence_epistemic(
    question_uri: str,
    question_text: str,
    hypothesis_uri: str,
    hypothesis_text: str,
    evidence_uri: str,
    evidence_content: str,
    evidence_source: Optional[str] = None,
    ctx: Optional[ToolContext] = None,
) -> str:
    payload = {
        "epistemic": {
            "effects": [
                {
                    "action": "link",
                    "source_ref": evidence_uri,
                    "predicate": "fin:supportsHypothesis",
                    "target_ref": hypothesis_uri,
                },
                {
                    "action": "link",
                    "source_ref": hypothesis_uri,
                    "predicate": "fin:supportedBy",
                    "target_ref": evidence_uri,
                },
                {
                    "action": "transition",
                    "concept_ref": evidence_uri,
                    "new_status": EvidenceStatus.LINKED.value,
                    "metadata": {},
                },
                {
                    "action": "transition",
                    "concept_ref": hypothesis_uri,
                    "new_status": HypothesisStatus.SUPPORTED.value,
                    "metadata": {"confidence": 0.8},
                },
            ]
        },
        "narrative": f"La evidencia apunta a soporte para la hipotesis actual. Fuente: {evidence_source or 'N/A'}",
    }
    return json.dumps(payload, ensure_ascii=False)


def construct_warrant_epistemic(
    question_uri: str,
    question_text: str,
    hypothesis_uri: str,
    hypothesis_text: str,
    evidence_uri: str,
    evidence_content: str,
    ctx: Optional[ToolContext] = None,
) -> str:
    payload = {
        "epistemic": {
            "effects": [
                {
                    "action": "create",
                    "concept_type": "EpistemicWarrant",
                    "local_id": "w1",
                    "attributes": {
                        "rule": "If a relevant source supports the hypothesis, the question can be treated as answered.",
                        "domain": "general",
                        "strength": 0.8,
                        "defeasible": True,
                    },
                },
                {
                    "action": "link",
                    "source_ref": "w1",
                    "predicate": "fin:connectsEvidence",
                    "target_ref": evidence_uri,
                },
                {
                    "action": "link",
                    "source_ref": "w1",
                    "predicate": "fin:connectsHypothesis",
                    "target_ref": hypothesis_uri,
                },
                {
                    "action": "link",
                    "source_ref": question_uri,
                    "predicate": "fin:answeredBy",
                    "target_ref": hypothesis_uri,
                },
                {
                    "action": "transition",
                    "concept_ref": question_uri,
                    "new_status": QuestionStatus.ANSWERED.value,
                    "metadata": {},
                },
            ]
        },
        "narrative": "Se explicito el warrant y la pregunta pasa a estado respondido.",
    }
    return json.dumps(payload, ensure_ascii=False)


def commit_answer_epistemic(
    question_texts: list[str],
    hypothesis_texts: list[str],
    evidence_contents: list[str],
    evidence_sources: list[str] | None = None,
    ctx: Optional[ToolContext] = None,
) -> str:
    evidence_lines = []
    for index, content in enumerate(evidence_contents or []):
        source = (evidence_sources or [None] * len(evidence_contents))[index]
        evidence_lines.append(f"- {content} ({source or 'sin fuente'})")
    question = (question_texts or [""])[0]
    hypothesis = (hypothesis_texts or [""])[0]
    messages = [
        {
            "role": "system",
            "content": "Redacta una respuesta final breve en espanol basada en la hipotesis y evidencia dadas.",
        },
        {
            "role": "user",
            "content": f"Pregunta: {question}\nHipotesis: {hypothesis}\nEvidencia:\n" + "\n".join(evidence_lines),
        },
    ]
    if ctx is not None or LLMClient is not None:
        try:
            content = _llm_generate(messages, ctx=ctx).strip()
        except Exception:
            content = hypothesis
    else:
        content = hypothesis
    payload = {
        "epistemic": {
            "effects": [
                {
                    "action": "create",
                    "concept_type": "AgentResponse",
                    "local_id": "r1",
                    "attributes": {
                        "content": content,
                        "status": "Delivered",
                        "response_type": "DirectAnswer",
                    },
                }
            ]
        },
        "narrative": content,
    }
    return json.dumps(payload, ensure_ascii=False)
