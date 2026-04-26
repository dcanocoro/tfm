from __future__ import annotations

from typing import Any


def extract_tokens_used(usages: list[dict[str, Any] | None]) -> int:
    total = 0
    for usage in usages:
        if not usage:
            continue
        value = (
            usage.get("total_tokens")
            or usage.get("total_token_count")
            or usage.get("tokens")
            or 0
        )
        try:
            total += int(value)
        except (TypeError, ValueError):
            continue
    return total


def extract_steps(trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    pending: dict[str, Any] | None = None

    for item in trace:
        kind = item.get("kind")
        if kind == "llm":
            action = item.get("action")
            pending = {
                "thought": item.get("thought") or "",
                "action": action,
            }
            if item.get("query"):
                pending["query"] = item.get("query") or ""
            if action == "finish":
                pending["answer"] = item.get("answer") or ""
                steps.append(pending)
                pending = None
        elif kind == "tool":
            step = pending or {"thought": "", "action": "search"}
            step["action"] = "search"
            step["query"] = step.get("query") or item.get("query") or ""
            step["observation"] = item.get("observation") or ""
            steps.append(step)
            pending = None

    if pending:
        steps.append(pending)
    return steps


def build_response_metrics(
    *,
    answer: str,
    trace: list[dict[str, Any]],
    step_count: int,
    termination: str,
    usages: list[dict[str, Any] | None],
    latency_ms: int,
) -> dict[str, Any]:
    return {
        "answer": answer,
        "steps": extract_steps(trace),
        "step_count": step_count,
        "termination": termination,
        "llm_calls": step_count,
        "tokens_used": extract_tokens_used(usages),
        "latency_ms": latency_ms,
    }
