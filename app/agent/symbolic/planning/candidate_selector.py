from __future__ import annotations

import logging
from typing import List, Optional

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.knowledge_model import OperatorSpec
from app.agent.symbolic.epistemic.registry import REGISTRY
from app.agent.symbolic.planning.state import PlanningState, TargetGoal

logger = logging.getLogger(__name__)

FINALIZER_OPERATOR_IDS = {"AnswerWebGrounded", "GenerateThesis"}


class EpistemicPreconditionEvaluator:
    def evaluate(self, op: OperatorSpec, belief_base: BeliefBase, planning_state: PlanningState) -> bool:
        if getattr(op, "sufficiency_required", False) and not (planning_state.sufficiency and planning_state.sufficiency.sufficient):
            return False
        if op.precondition_kind == "sparql":
            return belief_base.ask(op.precondition)
        return self._evaluate_epistemic(op.epistemic_preconditions, belief_base)

    def _evaluate_epistemic(self, preconditions, belief_base: BeliefBase) -> bool:
        for precondition in preconditions:
            spec = REGISTRY.get(precondition.concept_type)
            filters = [f"?node a <{spec.rdf_class.replace('fin:', 'http://fin-agent.org/ontology/')}> ."]
            if precondition.status:
                filters.append(f'?node <http://fin-agent.org/ontology/status> "{precondition.status}" .')
            relation_block = ""
            if precondition.relation:
                relation_block = f"?node <{precondition.relation.replace('fin:', 'http://fin-agent.org/ontology/')}> ?related ."
            query = "ASK { " + " ".join(filters) + (" FILTER NOT EXISTS { " + relation_block + " } " if precondition.negated and relation_block else relation_block) + " }"
            if not belief_base.ask(query, target="workbench"):
                return False
        return True


class CandidateSelector:
    """Filters executable operators by preconditions and technical guardrails."""

    def __init__(
        self,
        belief_base: BeliefBase,
        operators: List[OperatorSpec],
        loop_guard_window: int = 8,
        loop_guard_max_repeats: int = 3,
    ) -> None:
        self.belief_base = belief_base
        self.operators = operators
        self.loop_guard_window = loop_guard_window
        self.loop_guard_max_repeats = loop_guard_max_repeats
        self.precondition_evaluator = EpistemicPreconditionEvaluator()

    def select(
        self,
        target: Optional[TargetGoal],
        planning_state: PlanningState,
        artifact_complete: bool = False,
    ) -> List[OperatorSpec]:
        executable = [
            op for op in self.operators
            if self.precondition_evaluator.evaluate(op, self.belief_base, planning_state)
        ]
        if not executable:
            return []

        non_clarifying = [op for op in executable if op.id != "AskClarifyingQuestion"]
        if non_clarifying:
            executable = non_clarifying

        non_finalizers = [op for op in executable if op.id not in FINALIZER_OPERATOR_IDS and not getattr(op, "sufficiency_required", False)]
        finalizers = [op for op in executable if op.id in FINALIZER_OPERATOR_IDS or getattr(op, "sufficiency_required", False)]
        if finalizers and non_finalizers and not artifact_complete:
            executable = non_finalizers
        elif finalizers and not non_finalizers:
            executable = finalizers

        if self._is_depth_exhausted(planning_state):
            max_depth = self._resolved_max_depth(planning_state)
            logger.info(
                "Depth exhaustion for target=%s history_len=%d max_depth=%d history_tail=%s candidates_before=%s",
                target.goal_id if target else None,
                len(planning_state.execution_history),
                max_depth,
                planning_state.execution_history[-8:],
                [op.id for op in executable],
            )
            if non_finalizers:
                executable = [op for op in executable if op.id in FINALIZER_OPERATOR_IDS]
            if not executable:
                logger.info("Depth exhausted and no finalizers available for target=%s", target.goal_id if target else None)
                return []

        recent = planning_state.execution_history[-self.loop_guard_window :]
        loop_safe = [op for op in executable if recent.count(op.id) < self.loop_guard_max_repeats]
        if loop_safe:
            return loop_safe
        logger.info("Loop guard removed all candidates for target=%s", target.goal_id if target else None)
        return []

    def _is_depth_exhausted(self, planning_state: PlanningState) -> bool:
        max_depth = self._resolved_max_depth(planning_state)
        if max_depth <= 0:
            return False
        return len(planning_state.execution_history) >= max_depth

    def _resolved_max_depth(self, planning_state: PlanningState) -> int:
        artifact = planning_state.artifact_state or {}
        spec = planning_state.artifact_spec
        max_depth = artifact.get("max_depth_hint")
        if max_depth is None and spec is not None:
            max_depth = spec.max_depth_hint
        try:
            max_depth = int(max_depth or 0)
        except Exception:
            max_depth = 0
        return max_depth
