from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.knowledge_model import DELIBERATIVE_OPERATORS, OPERATORS, OperatorSpec
from app.agent.symbolic.planning.candidate_selector import CandidateSelector
from app.agent.symbolic.planning.focus_resolver import FocusResolver
from app.agent.symbolic.planning.policies import HeuristicPolicy, PlannerPolicy, PolicyDecision
from app.agent.symbolic.planning.state import PlanningState, TargetGoal
from app.agent.symbolic.planning.state_builder import PlanningStateBuilder
from app.agent.symbolic.planning.sufficiency_evaluator import SufficiencyEvaluator


@dataclass
class SymbolicPlanResult:
    """Decision for a single planner step."""

    kind: str  # "action" | "ask_user" | "finish" | "fail"
    selected_operator: Optional[OperatorSpec] = None
    valid_operators: List[OperatorSpec] = field(default_factory=list)
    answer: Optional[str] = None
    why: str = ""
    policy_name: Optional[str] = None
    decision: Dict[str, Any] = field(default_factory=dict)
    fallback_used: bool = False
    target_goal_id: Optional[str] = None
    planning_state: Optional[PlanningState] = None
    target_goal: Optional[TargetGoal] = None


class SymbolicPlanner:
    """Planner coordinator. Reads state, resolves focus, selects candidates, calls policy."""

    def __init__(
        self,
        belief_base: BeliefBase,
        policy: Optional[PlannerPolicy] = None,
        operators: Optional[List[OperatorSpec]] = None,
        loop_guard_window: int = 8,
        loop_guard_max_repeats: int = 3,
    ) -> None:
        self.belief_base = belief_base
        self.operators = operators or OPERATORS
        self.operator_by_id = {op.id: op for op in self.operators}
        self.policy = policy or HeuristicPolicy()
        self.state_builder = PlanningStateBuilder(belief_base)
        self.focus_resolver = FocusResolver(belief_base)
        self.candidate_selector = CandidateSelector(
            belief_base=belief_base,
            operators=self.operators,
            loop_guard_window=loop_guard_window,
            loop_guard_max_repeats=loop_guard_max_repeats,
        )
        self.sufficiency_evaluator = SufficiencyEvaluator()

    async def aplan(
        self,
        planning_state: Optional[PlanningState] = None,
        workbench_snapshot: Optional[Dict[str, Any]] = None,
        execution_history: Optional[List[str]] = None,
    ) -> SymbolicPlanResult:
        if planning_state is not None:
            state = planning_state
        else:
            snapshot = dict(workbench_snapshot or {})
            if execution_history is not None and "execution_history" not in snapshot:
                snapshot["execution_history"] = list(execution_history)
            state = self.state_builder.build(snapshot)
        target = self.focus_resolver.resolve(state)
        if not target:
            return SymbolicPlanResult(
                kind="fail",
                answer="I cannot proceed. There is no active root goal.",
                why="Missing active goal in planning state.",
                policy_name="guardrail",
                planning_state=state,
            )

        if state.artifact_spec is None:
            return SymbolicPlanResult(
                kind="fail",
                answer=f"No artifact is bound to goal '{target.goal_id}'.",
                why="Emergent mode requires goal.artifact_id.",
                policy_name="guardrail",
                target_goal_id=target.goal_id,
                planning_state=state,
                target_goal=target,
            )

        if self.sufficiency_evaluator.is_sufficient(self.belief_base):
            commit_answer = next((op for op in self.operators if op.id == "CommitAnswer"), None)
            if commit_answer:
                return SymbolicPlanResult(
                    kind="action",
                    selected_operator=commit_answer,
                    valid_operators=[commit_answer],
                    why="Sufficiency(W)=true. CommitAnswer selected.",
                    policy_name="guardrail",
                    target_goal_id=target.goal_id,
                    planning_state=state,
                    target_goal=target,
                )
            return SymbolicPlanResult(
                kind="fail",
                answer="Sufficiency reached but CommitAnswer is not available.",
                why="Sufficiency(W)=true without CommitAnswer candidate.",
                policy_name="guardrail",
                target_goal_id=target.goal_id,
                planning_state=state,
                target_goal=target,
            )

        candidates = self.candidate_selector.select(target, state, artifact_complete=False)
        if not candidates:
            return SymbolicPlanResult(
                kind="ask_user",
                answer=self._clarifying_question(target.params),
                why=f"No executable operators for target '{target.goal_id}'.",
                policy_name="guardrail",
                target_goal_id=target.goal_id,
                planning_state=state,
                target_goal=target,
            )

        policy_context = {
            "execution_history": state.execution_history,
            "artifact_id": state.artifact_spec.id if state.artifact_spec else None,
            "intent_type": state.intent_type,
            "has_draft_answer": state.has_draft_answer,
            "has_final_answer": state.has_final_answer,
            "heuristic_value": state.heuristic_value,
            "heuristic_terms": state.heuristic_terms,
            "sufficiency": state.sufficiency,
        }
        policy_decision = await self.policy.adecide(
            target_goal=self._target_to_policy_payload(target),
            candidate_operators=candidates,
            context=policy_context,
        )
        validated = self._normalize_decision(policy_decision, state, candidates)
        return self._to_plan_result(validated, candidates, state, target)

    def _normalize_decision(
        self,
        decision: PolicyDecision,
        planning_state: PlanningState,
        candidates: List[OperatorSpec],
    ) -> PolicyDecision:
        candidate_ids = {op.id for op in candidates}
        if decision.kind == "action" and decision.operator_id in candidate_ids:
            return decision
        if decision.kind == "finish" and self.sufficiency_evaluator.is_sufficient(self.belief_base):
            return decision
        if decision.kind == "ask_user":
            return decision
        fallback = candidates[0] if candidates else None
        if fallback is None:
            return PolicyDecision(kind="fail", why="No valid decision and no candidates.", policy_name="guardrail")
        return PolicyDecision(
            kind="action",
            operator_id=fallback.id,
            why=f"Policy decision normalized to first valid candidate '{fallback.id}'.",
            policy_name=(decision.policy_name or "policy") + "+guardrail",
            fallback_used=True,
            raw_decision={
                "original": decision.raw_decision or {"kind": decision.kind, "operator_id": decision.operator_id},
                "normalized_to": fallback.id,
            },
        )

    def _to_plan_result(
        self,
        decision: PolicyDecision,
        valid_operators: List[OperatorSpec],
        planning_state: PlanningState,
        target: TargetGoal,
    ) -> SymbolicPlanResult:
        selected = None
        if decision.operator_id:
            selected = next((op for op in valid_operators if op.id == decision.operator_id), None)
            if not selected:
                selected = self.operator_by_id.get(decision.operator_id)
        return SymbolicPlanResult(
            kind=decision.kind,
            selected_operator=selected,
            valid_operators=valid_operators,
            answer=decision.answer,
            why=decision.why,
            policy_name=decision.policy_name,
            decision=decision.raw_decision or {"kind": decision.kind, "operator_id": decision.operator_id},
            fallback_used=decision.fallback_used,
            target_goal_id=target.goal_id,
            planning_state=planning_state,
            target_goal=target,
        )

    def _target_to_policy_payload(self, target: TargetGoal) -> Dict[str, Any]:
        return {
            "goal_id": target.goal_id,
            "params": target.params,
            "satisfied": False,
            "parent_goal_id": target.root_goal_id if not target.is_root else None,
        }

    def _clarifying_question(self, params: Dict[str, Any]) -> str:
        ambiguity_reason = (params or {}).get("ambiguity_reason")
        if ambiguity_reason:
            return f"Necesito aclarar un punto antes de continuar: {ambiguity_reason}"
        return "Necesito un poco mas de contexto para continuar. Que objetivo exacto quieres lograr?"
