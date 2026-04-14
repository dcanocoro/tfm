from __future__ import annotations

import json
import logging
from dataclasses import asdict, is_dataclass
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Tuple

from app.agent.symbolic.knowledge_model import OperatorSpec

logger = logging.getLogger(__name__)


def _json_ready(value: Any) -> Any:
    if value is None:
        return None
    if is_dataclass(value):
        return asdict(value)
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if hasattr(value, "__dict__"):
        return dict(value.__dict__)
    return value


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
            return PolicyDecision(kind="fail", why="No candidates available for heuristic policy.", policy_name="heuristic")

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
            policy_name="heuristic",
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
        candidate_ids = [op.id for op in candidate_operators]
        operators_payload = [
            {
                "id": op.id,
                "description": op.description,
                "tool_name": op.tool_name,
                "expected_effects": op.expected_effects,
                "tags": op.tags,
                "expected_h_delta": op.expected_h_delta,
                "epistemic_effects": [effect.model_dump() for effect in op.epistemic_effects],
            }
            for op in candidate_operators
        ]

        system = (
            "You are a symbolic planning policy for a neurosymbolic agent.\n"
            "Your ONLY job is to select which operator to execute next.\n\n"
            "## Output format\n"
            "Return a single JSON object with exactly these fields:\n"
            "  kind        : string, one of: action | finish | fail\n"
            "  operator_id : string, the id of the selected operator (required when kind=action)\n"
            "  confidence  : float between 0.0 and 1.0\n"
            "  why         : string, one sentence explaining the choice\n\n"
            "## Hard rules — never violate these\n"
            "1. If `candidates` is non-empty, kind MUST be 'action'. "
            "   Never return 'ask_user' or 'fail' when there are candidates available.\n"
            "2. When kind='action', operator_id MUST be exactly one of the ids "
            "   listed in `candidates`. Any other value is invalid.\n"
            "3. kind='finish' is only valid when execution_history_tail shows "
            "   a delivered answer already exists. Do not use it speculatively.\n"
            "4. kind='fail' is only valid when candidates is empty and "
            "   finish is not warranted.\n"
            "5. Never invent operator ids. Use only the ids provided in `candidates`.\n\n"
            "## Selection criteria (when multiple candidates exist)\n"
            "- Prefer operators with tags ['entity-focused'] when the goal params "
            "  contain a ticker or entity.\n"
            "- Prefer operators NOT present in execution_history_tail (novelty).\n"
            "- Prefer operators whose expected_effects directly advance the goal.\n"
            "\n"
            "## Multi-source retrieval\n"
            "Operators tagged ['db', 'financials'] query an internal structured database.\n"
            "Operators tagged ['web'] search the internet for recent/qualitative information.\n"
            "Both types write to the same WorkingSet and are consumed by the same answer operator.\n"
            "Decision criteria:\n"
            "- If the goal has a ticker AND the question needs structured financial data: prefer DB operators first.\n"
            "- If the question needs recent news or qualitative context: prefer web operators.\n"
            "- Both can run in the same session; running one does NOT prevent running the other.\n"
            "- After at least one retrieval has run (retrievalReady=true in effects), "
            "you may answer immediately OR run a second source for richer context.\n"
        )

        user = json.dumps(
            {
                "target_goal_id": target_id,
                "intent_type": intent,
                "heuristic_value": context.get("heuristic_value"),
                "heuristic_terms": _json_ready(context.get("heuristic_terms")),
                "sufficiency": context.get("sufficiency"),
                "execution_history_tail": history[-8:],
                "active_hypotheses": context.get("active_hypotheses") or [],
                "open_gaps": context.get("open_gaps") or [],
                "active_conflicts": context.get("active_conflicts") or [],
                "candidates": operators_payload,
                "candidate_ids": candidate_ids,  # repeated explicitly to reduce hallucination
            },
            ensure_ascii=True,
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def _parse(self, raw: str, candidate_ids: set[str]) -> PolicyDecision:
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

        operator_id = data.get("operator_id")

        # Guard: ask_user is never valid from LLMPolicy — FallbackPolicy handles escalation
        if kind == "ask_user":
            logger.warning(
                "LLMPolicy returned ask_user — coercing to fail so FallbackPolicy escalates. "
                "Raw decision: %s", data
            )
            kind = "fail"

        # Guard: action with invalid or missing operator_id
        if kind == "action" and (not operator_id or operator_id not in candidate_ids):
            logger.warning(
                "LLMPolicy returned action with invalid operator_id='%s'. "
                "Valid candidates: %s. Coercing to fail.", operator_id, candidate_ids
            )
            kind = "fail"
            operator_id = None

        confidence = data.get("confidence")
        try:
            confidence = float(confidence) if confidence is not None else None
        except Exception:
            confidence = None

        return PolicyDecision(
            kind=kind,
            operator_id=operator_id,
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
            return PolicyDecision(
                kind="fail",
                why="LLM client not configured.",
                policy_name="llm",
            )

        candidate_ids = {op.id for op in candidate_operators}

        try:
            response = await self.llm_client.achat(
                self._messages(target_goal, candidate_operators, context),
                response_format={"type": "json_object"},
            )
            content = response["message"].content
            decision = self._parse(content, candidate_ids)
            if decision.confidence is not None and decision.confidence < self.min_confidence:
                logger.info(
                    "LLMPolicy low confidence=%.2f for operator='%s' — FallbackPolicy may escalate.",
                    decision.confidence, decision.operator_id,
                )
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
