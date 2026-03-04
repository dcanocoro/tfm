from __future__ import annotations

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.planning.state import PlanningState


class FinishEvaluator:
    """Artifact-completion evaluator. Single source of truth: ArtifactSpec.completion_condition."""

    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base

    def is_finished(self, planning_state: PlanningState) -> bool:
        artifact_spec = planning_state.artifact_spec
        if not artifact_spec:
            return False
        return self.belief_base.ask(artifact_spec.completion_condition)
