from __future__ import annotations

import logging
from typing import List, Optional

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.knowledge_model import OperatorSpec
from app.agent.symbolic.planning.state import PlanningState, TargetGoal

logger = logging.getLogger(__name__)


class CandidateSelector:
    """Filters executable operators based on preconditions, bias and loop guards."""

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

    def select(self, target: Optional[TargetGoal], planning_state: PlanningState) -> List[OperatorSpec]:
        valid = [op for op in self.operators if self.belief_base.ask(op.precondition)]
        if not valid:
            return []

        scoped = valid
        if target and target.spec.operator_bias:
            bias = set(target.spec.operator_bias)
            scoped = [op for op in scoped if op.id in bias]
            if not scoped:
                return []

        artifact_spec = planning_state.artifact_spec
        if artifact_spec and artifact_spec.operator_bias:
            bias = set(artifact_spec.operator_bias)
            artifact_scoped = [op for op in scoped if op.id in bias]
            if artifact_scoped:
                scoped = artifact_scoped

        non_clarifying = [op for op in scoped if op.id != "AskClarifyingQuestion"]
        if non_clarifying:
            scoped = non_clarifying

        if self._is_depth_exhausted(planning_state):
            finalizers = [op for op in scoped if op.id in {"FinalizeAnswer", "GenerateThesis"}]
            if finalizers:
                scoped = finalizers

        recent = planning_state.execution_history[-self.loop_guard_window :]
        loop_safe = [op for op in scoped if recent.count(op.id) < self.loop_guard_max_repeats]
        if loop_safe:
            return loop_safe
        logger.info("Loop guard removed all candidates for target=%s", target.goal_id if target else None)
        return []

    def _is_depth_exhausted(self, planning_state: PlanningState) -> bool:
        artifact = planning_state.artifact_state or {}
        spec = planning_state.artifact_spec
        max_depth = artifact.get("max_depth_hint")
        if max_depth is None and spec is not None:
            max_depth = spec.max_depth_hint
        try:
            max_depth = int(max_depth or 0)
        except Exception:
            max_depth = 0
        if max_depth <= 0:
            return False
        return len(planning_state.execution_history) >= max_depth
