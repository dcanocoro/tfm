from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Tuple

from app.agent.symbolic.knowledge_model import OperatorSpec

logger = logging.getLogger(__name__)


@dataclass
class PolicyDecision:
    kind: str  # "action" | "ask_user" | "finish" | "fail"
    operator_id: Optional[str] = None
    answer: Optional[str] = None
    why: str = ""
    confidence: Optional[float] = None
    policy_name: str = ""
    fallback_used: bool = False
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
    """Deterministic baseline policy matching current symbolic behavior."""

    PRIORITY_MAP: Dict[str, int] = {
        "ExtractInvestorProfile": 100,
        "FormulateStrategy": 90,
        "ResolveFocusEntity": 85,
        "BuildUniverse": 80,
        "WebSearchCompany": 75,
        "AnalyzeUniverse": 70,
        "GenerateThesis": 60,
        "AnswerDirectly": 68,
        "ResearchTopic": 69,
        "WebSearchGeneral": 62,
        "DeepResearchTopic": 64,
        "Synthesize": 72,
        "StructureResponse": 67,
        "FinalizeAnswer": 66,
        "AskClarifyingQuestion": 10,
    }

    COST_PENALTY_MAP: Dict[str, int] = {
        "AnswerDirectly": 0,
        "Synthesize": 2,
        "FinalizeAnswer": 1,
        "StructureResponse": 1,
        "ResearchTopic": 4,
        "DeepResearchTopic": 5,
        "WebSearchGeneral": 4,
        "WebSearchCompany": 4,
        "GenerateThesis": 6,
    }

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
        operator_bias: List[str],
    ) -> List[Tuple[int, int, str, OperatorSpec]]:
        bias_set = set(operator_bias or [])
        scored: List[Tuple[int, int, str, OperatorSpec]] = []
        for op in candidate_operators:
            base = self.PRIORITY_MAP.get(op.id, 0)
            bias_bonus = 18 if op.id in bias_set else 0
            rep_penalty = self._repetition_penalty(op.id, history)
            cost_penalty = self.COST_PENALTY_MAP.get(op.id, 0)
            total = base + bias_bonus - rep_penalty - cost_penalty
            scored.append((total, base, op.id, op))
        scored.sort(reverse=True)
        return scored

    async def adecide(
        self,
        target_goal: Optional[Dict[str, Any]],
        candidate_operators: List[OperatorSpec],
        context: Dict[str, Any],
    ) -> PolicyDecision:
        if not candidate_operators:
            return PolicyDecision(kind="fail", why="No candidates available for heuristic policy.", policy_name="heuristic")

        history = context.get("execution_history") or []
        operator_bias = context.get("operator_bias") or []
        ranked = self.rank(candidate_operators, history=history, operator_bias=operator_bias)
        selected = ranked[0][3]
        return PolicyDecision(
            kind="action",
            operator_id=selected.id,
            why=f"Heuristic score={ranked[0][0]} among {len(candidate_operators)} candidates.",
            confidence=1.0,
            policy_name="heuristic",
            raw_decision={"ranked": [{"operator_id": item[3].id, "score": item[0]} for item in ranked]},
        )


class LLMPolicy:
    """Policy that asks an LLM to pick an action from valid candidates."""

    def __init__(self, llm_client: Any, min_confidence: float = 0.50) -> None:
        self.llm_client = llm_client
        self.min_confidence = min_confidence

    def _messages(
        self,
        target_goal: Optional[Dict[str, Any]],
        candidate_operators: List[OperatorSpec],
        context: Dict[str, Any],
    ) -> List[Dict[str, str]]:
        target_id = (target_goal or {}).get("goal_id")
        intent = context.get("intent_type") or "UnknownIntent"
        history = context.get("execution_history") or []
        operators_payload = [
            {
                "id": op.id,
                "description": op.description,
                "tool_name": op.tool_name,
                "expected_effects": op.expected_effects,
                "tags": op.tags,
            }
            for op in candidate_operators
        ]
        system = (
            "You are a symbolic planning policy. Choose only among candidate operators.\n"
            "Return JSON: {kind, operator_id, confidence, why}.\n"
            "Rules:\n"
            "1) Prefer kind='action'.\n"
            "2) operator_id must be one candidate id when kind='action'.\n"
            "3) Use kind='ask_user' only when context is clearly missing.\n"
            "4) Use kind='finish' only when there is a delivered/final answer already.\n"
        )
        user = json.dumps(
            {
                "target_goal_id": target_id,
                "intent_type": intent,
                "execution_history_tail": history[-8:],
                "candidates": operators_payload,
            },
            ensure_ascii=True,
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def _parse(self, raw: str) -> PolicyDecision:
        try:
            data = json.loads(raw or "{}")
        except Exception:
            return PolicyDecision(
                kind="fail",
                why="LLM policy produced invalid JSON.",
                policy_name="llm",
                raw_decision={"raw": raw},
            )

        kind = str(data.get("kind") or "fail")
        if kind not in {"action", "ask_user", "finish", "fail"}:
            kind = "fail"
        confidence = data.get("confidence")
        try:
            confidence = float(confidence) if confidence is not None else None
        except Exception:
            confidence = None

        return PolicyDecision(
            kind=kind,
            operator_id=data.get("operator_id"),
            answer=data.get("answer"),
            why=str(data.get("why") or "LLM decision."),
            confidence=confidence,
            policy_name="llm",
            raw_decision=data if isinstance(data, dict) else {"raw": raw},
        )

    async def adecide(
        self,
        target_goal: Optional[Dict[str, Any]],
        candidate_operators: List[OperatorSpec],
        context: Dict[str, Any],
    ) -> PolicyDecision:
        if not self.llm_client:
            return PolicyDecision(kind="fail", why="LLM client not configured.", policy_name="llm")

        try:
            response = await self.llm_client.achat(
                self._messages(target_goal, candidate_operators, context),
                response_format={"type": "json_object"},
            )
            content = response["message"].content
            decision = self._parse(content)
            if decision.confidence is not None and decision.confidence < self.min_confidence:
                decision.why = f"{decision.why} (low confidence={decision.confidence:.2f})"
            return decision
        except Exception as exc:
            logger.warning("LLM policy failed: %s", exc)
            return PolicyDecision(
                kind="fail",
                why=f"LLM policy error: {exc}",
                policy_name="llm",
            )


class FallbackPolicy:
    def __init__(
        self,
        primary: PlannerPolicy,
        secondary: PlannerPolicy,
        min_confidence: float = 0.50,
    ) -> None:
        self.primary = primary
        self.secondary = secondary
        self.min_confidence = min_confidence

    def _should_fallback(self, decision: PolicyDecision, candidate_ids: set[str]) -> bool:
        if decision.kind == "fail":
            return True
        if decision.kind == "action" and (not decision.operator_id or decision.operator_id not in candidate_ids):
            return True
        if decision.confidence is not None and decision.confidence < self.min_confidence:
            return True
        return False

    async def adecide(
        self,
        target_goal: Optional[Dict[str, Any]],
        candidate_operators: List[OperatorSpec],
        context: Dict[str, Any],
    ) -> PolicyDecision:
        candidate_ids = {op.id for op in candidate_operators}
        primary_decision = await self.primary.adecide(target_goal, candidate_operators, context)
        if not self._should_fallback(primary_decision, candidate_ids):
            return primary_decision

        secondary_decision = await self.secondary.adecide(target_goal, candidate_operators, context)
        secondary_decision.fallback_used = True
        secondary_decision.raw_decision = {
            "primary": primary_decision.raw_decision or {"kind": primary_decision.kind, "why": primary_decision.why},
            "secondary": secondary_decision.raw_decision,
        }
        if not secondary_decision.why:
            secondary_decision.why = "Fallback policy selected secondary decision."
        return secondary_decision


class CascadePolicy:
    """Optional combinator: primary ranks, secondary decides over top-k."""

    def __init__(self, ranker: HeuristicPolicy, decider: PlannerPolicy, top_k: int = 3) -> None:
        self.ranker = ranker
        self.decider = decider
        self.top_k = max(1, top_k)

    async def adecide(
        self,
        target_goal: Optional[Dict[str, Any]],
        candidate_operators: List[OperatorSpec],
        context: Dict[str, Any],
    ) -> PolicyDecision:
        if not candidate_operators:
            return PolicyDecision(kind="fail", why="No candidates for cascade policy.", policy_name="cascade")

        ranked = self.ranker.rank(
            candidate_operators,
            history=context.get("execution_history") or [],
            operator_bias=context.get("operator_bias") or [],
        )
        top_candidates = [item[3] for item in ranked[: self.top_k]]
        decision = await self.decider.adecide(target_goal, top_candidates, context)
        decision.raw_decision = {
            "top_k": [op.id for op in top_candidates],
            "decider": decision.raw_decision,
        }
        return decision


class EnsemblePolicy:
    """Optional combinator: pick highest confidence valid action among multiple policies."""

    def __init__(self, policies: List[PlannerPolicy]) -> None:
        self.policies = policies

    async def adecide(
        self,
        target_goal: Optional[Dict[str, Any]],
        candidate_operators: List[OperatorSpec],
        context: Dict[str, Any],
    ) -> PolicyDecision:
        if not self.policies:
            return PolicyDecision(kind="fail", why="No policies configured in ensemble.", policy_name="ensemble")
        decisions = [await policy.adecide(target_goal, candidate_operators, context) for policy in self.policies]
        candidate_ids = {op.id for op in candidate_operators}
        valid = [
            d for d in decisions
            if (d.kind == "action" and d.operator_id in candidate_ids) or d.kind in {"ask_user", "finish"}
        ]
        if not valid:
            return PolicyDecision(
                kind="fail",
                why="No valid ensemble decision.",
                policy_name="ensemble",
                raw_decision={"decisions": [d.raw_decision for d in decisions]},
            )
        best = max(valid, key=lambda d: d.confidence if d.confidence is not None else 0.0)
        best.raw_decision = {"decisions": [d.raw_decision for d in decisions], "selected": best.raw_decision}
        best.policy_name = best.policy_name or "ensemble"
        return best
