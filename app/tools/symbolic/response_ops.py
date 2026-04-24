from __future__ import annotations

from typing import Any, Dict, Optional

from app.llm_client.llm_client import LLMClient
from app.tools.neural.context import ToolContext


def _llm_generate(messages: list[dict[str, str]], ctx: Optional[ToolContext] = None) -> str:
    llm = (ctx.llm_client if ctx and ctx.llm_client else None) or LLMClient()
    response = llm.chat(messages)
    message = response.get("message")
    return getattr(message, "content", "") or ""


def answer_directly(
    user_text: str,
    question_context: Optional[str] = None,
    web_context: Optional[str] = None,
    sections_spec: Optional[str] = None,
    response_type: Optional[str] = None,
    status_override: Optional[str] = None,
    ctx: Optional[ToolContext] = None,
) -> Dict[str, Any]:
    del sections_spec
    has_web_context = bool((web_context or "").strip())
    prompt = (
        "Responde en espanol con precision y utilidad. "
        "Prioriza evidencia factual y evita relleno."
    )
    if has_web_context:
        prompt += (
            " Debes basarte en el bloque WEB_CONTEXT como fuente principal. "
            "Si hay conflicto entre conocimiento general y WEB_CONTEXT, prioriza WEB_CONTEXT."
        )

    user_prompt = (
        f"Consulta: {user_text}\n"
        f"Contexto de la pregunta: {question_context or 'N/A'}\n"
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
        "response_type": str(response_type or "DirectAnswer"),
    }
