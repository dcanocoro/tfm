from __future__ import annotations

from dataclasses import dataclass, field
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


def _summarize(value: Any, max_chars: int = 600) -> Any:
    if isinstance(value, str):
        return value if len(value) <= max_chars else value[: max_chars - 3] + "..."
    if isinstance(value, list):
        return [_summarize(item, max_chars=200) for item in value[:5]]
    if isinstance(value, dict):
        return {str(k): _summarize(v, max_chars=200) for k, v in list(value.items())[:12]}
    return value


@dataclass
class B1MetricsCollector:
    usages: list[dict[str, Any] | None] = field(default_factory=list)
    latency_seconds: list[float] = field(default_factory=list)
    operator_sequence: list[str] = field(default_factory=list)
    deliberation_trace: list[dict[str, Any]] = field(default_factory=list)
    tavily_calls: int = 0

    def record_llm_call(
        self,
        *,
        operator: str,
        usage: dict[str, Any] | None,
        latency: float | None,
        internal: bool,
    ) -> None:
        self.usages.append(usage)
        self.latency_seconds.append(float(latency or 0.0))
        if internal and self.deliberation_trace:
            self.deliberation_trace[-1]["llm_internal_calls"] = (
                int(self.deliberation_trace[-1].get("llm_internal_calls") or 0) + 1
            )
            self.deliberation_trace[-1]["tokens"] = (
                int(self.deliberation_trace[-1].get("tokens") or 0)
                + extract_tokens_used([usage])
            )

    def begin_operator(self, operator: str, args: dict[str, Any]) -> int:
        normalized = _normalize_operator(operator)
        self.operator_sequence.append(normalized)
        self.deliberation_trace.append(
            {
                "step": len(self.deliberation_trace) + 1,
                "operator": normalized,
                "args_summary": _summarize(args),
                "output_summary": None,
                "llm_internal_calls": 0,
                "tokens": 0,
            }
        )
        return len(self.deliberation_trace) - 1

    def finish_operator(self, trace_index: int, output: Any) -> None:
        if 0 <= trace_index < len(self.deliberation_trace):
            self.deliberation_trace[trace_index]["output_summary"] = _summarize(output)

    def fail_operator(self, trace_index: int, error: str) -> None:
        if 0 <= trace_index < len(self.deliberation_trace):
            self.deliberation_trace[trace_index]["error"] = error

    def record_tavily_call(self, latency: float | None = None) -> None:
        self.tavily_calls += 1
        self.latency_seconds.append(float(latency or 0.0))


def _normalize_operator(name: str) -> str:
    mapping = {
        "frame_question": "frame",
        "probe_target": "probe",
        "synthesize_state": "synthesize",
        "reconsider_state": "reconsider",
        "commit_answer": "commit",
        "web_search": "web_search",
    }
    return mapping.get(name, name)


def build_response_metrics(
    *,
    answer: str,
    step_count: int,
    termination: str,
    collector: B1MetricsCollector,
    error: str | None = None,
) -> dict[str, Any]:
    sequence = collector.operator_sequence
    counts = {name: sequence.count(name) for name in ["frame", "probe", "synthesize", "reconsider", "commit", "web_search"]}
    result = {
        "answer": answer,
        "answer_word_count": len(answer.split()) if answer else 0,
        "step_count": step_count,
        "termination": termination,
        "operator_sequence": sequence,
        "frame_calls": counts["frame"],
        "probe_calls": counts["probe"],
        "synthesize_calls": counts["synthesize"],
        "reconsider_calls": counts["reconsider"],
        "commit_calls": counts["commit"],
        "web_search_calls": counts["web_search"],
        "committed_without_synthesize": counts["commit"] > 0 and counts["synthesize"] == 0,
        "committed_without_probe": counts["commit"] > 0 and counts["probe"] == 0,
        "total_llm_calls": len(collector.usages),
        "total_tokens": extract_tokens_used(collector.usages),
        "total_latency_ms": int(sum(collector.latency_seconds) * 1000),
        "tavily_calls": collector.tavily_calls,
        "deliberation_trace": collector.deliberation_trace,
    }
    if error:
        result["error"] = error
    return result

