from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Tuple

from app.agent.symbolic.knowledge_model import OperatorSpec


@dataclass
class PolicyDecision:
    kind: str  # "action" | "ask_user" | "finish" | "fail"
    operator_id: Optional[str] = None
    answer: Optional[str] = None
    why: str = ""
    confidence: Optional[float] = None
    raw_decision: Dict[str, Any] = field(default_factory=dict)


class PlannerPolicy(Protocol):
    async def adecide(
        self,
        target_goal: Optional[Dict[str, Any]],
        candidate_operators: List[OperatorSpec],
        context: Dict[str, Any],
    ) -> PolicyDecision:
        ...


class HeuristicPolicy:
    """Deterministic structural policy without domain-specific semantics."""

    def __init__(self, repetition_window: int = 6, repetition_penalty: int = 7) -> None:
        self.repetition_window = repetition_window
        self.repetition_penalty = repetition_penalty

    def _repetition_penalty(self, operator_id: str, history: List[str]) -> int:
        recent = history[-self.repetition_window :]
        return sum(1 for executed in recent if executed == operator_id) * self.repetition_penalty

    def rank(
        self,
        candidate_operators: List[OperatorSpec],
        history: List[str],
        heuristic_value: float = 0.0,
    ) -> List[Tuple[float, int, str, OperatorSpec]]:
        scored: List[Tuple[float, int, str, OperatorSpec]] = []
        for op in candidate_operators:
            rep_penalty = self._repetition_penalty(op.id, history)
            delta = float(op.expected_h_delta if op.expected_h_delta is not None else 0.0)
            scored.append((delta + rep_penalty, rep_penalty, op.id, op))
        scored.sort(key=lambda item: (item[0], item[1], item[2]))
        return scored

    async def adecide(
        self,
        target_goal: Optional[Dict[str, Any]],
        candidate_operators: List[OperatorSpec],
        context: Dict[str, Any],
    ) -> PolicyDecision:
        if not candidate_operators:
            return PolicyDecision(kind="fail", why="No candidates available for heuristic policy.")

        history = context.get("execution_history") or []
        ranked = self.rank(
            candidate_operators,
            history=history,
            heuristic_value=float(context.get("heuristic_value") or 0.0),
        )
        selected = ranked[0][3]
        heuristic_terms = context.get("heuristic_terms")
        return PolicyDecision(
            kind="action",
            operator_id=selected.id,
            why=(
                f"{selected.id} seleccionado: expected_h_delta={selected.expected_h_delta or 0.0}, "
                f"rep_penalty={ranked[0][1]}, heuristic_terms={heuristic_terms}."
            ),
            confidence=1.0,
            raw_decision={
                "ranked": [
                    {
                        "operator_id": item[3].id,
                        "score": item[0],
                        "repetition_penalty": item[1],
                        "expected_h_delta": item[3].expected_h_delta,
                    }
                    for item in ranked
                ]
            },
        )
