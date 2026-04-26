from __future__ import annotations

import json
import time
from typing import Any

from fastapi import APIRouter

from app.schemas.agent_schemas import ChatRequest

from .agent import BaselineReactAgent, MAX_STEPS
from .metrics import build_response_metrics

router = APIRouter(prefix="/baseline", tags=["baseline"])


def _parse_json_args(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _trace_from_messages(messages: list[Any]) -> list[dict[str, Any]]:
    trace: list[dict[str, Any]] = []
    for message in messages:
        message_type = getattr(message, "type", None)
        if message_type == "ai":
            function_call = getattr(message, "additional_kwargs", {}).get("function_call")
            content = str(getattr(message, "content", "") or "")
            if function_call:
                action = function_call.get("name")
                args = _parse_json_args(str(function_call.get("arguments") or ""))
                trace.append(
                    {
                        "kind": "llm",
                        "thought": content,
                        "action": "search" if action == "web_search" else "finish",
                        "query": args.get("query"),
                        "answer": args.get("answer"),
                    }
                )
            else:
                trace.append(
                    {
                        "kind": "llm",
                        "thought": content,
                        "action": "finish",
                        "answer": content,
                    }
                )
        elif message_type == "tool":
            additional_kwargs = getattr(message, "additional_kwargs", {})
            trace.append(
                {
                    "kind": "tool",
                    "query": additional_kwargs.get("query"),
                    "observation": str(getattr(message, "content", "") or ""),
                }
            )
    return trace


@router.post("/run")
def run(req: ChatRequest):
    started = time.perf_counter()
    agent = BaselineReactAgent(max_steps=MAX_STEPS)
    result = agent.run(req.message)
    latency_ms = int((time.perf_counter() - started) * 1000)

    messages = list(result.get("messages") or [])
    trace = _trace_from_messages(messages)
    answer = str(result.get("final_answer") or "")
    termination = str(result.get("termination") or "step_limit")
    step_count = int(result.get("step_count") or 0)

    return build_response_metrics(
        answer=answer,
        trace=trace,
        step_count=step_count,
        termination=termination,
        usages=agent.usages,
        latency_ms=latency_ms,
    )
