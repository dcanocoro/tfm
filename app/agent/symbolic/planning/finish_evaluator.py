from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.planning.state import PlanningState


@dataclass
class CompletionState:
    artifact_complete: bool
    section_states: Dict[str, bool]


class FinishEvaluator:
    """Artifact completion evaluator using dynamic section conditions."""

    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base

    def evaluate(self, planning_state: PlanningState) -> CompletionState:
        artifact_spec = planning_state.artifact_spec
        if not artifact_spec:
            return CompletionState(artifact_complete=False, section_states={})

        required_sections = [section for section in artifact_spec.sections if section.required]
        section_states: Dict[str, bool] = {
            section.id: bool(self.belief_base.ask(section.completion_condition))
            for section in required_sections
        }
        sections_complete = all(section_states.values()) if required_sections else False
        # Evaluate artifact-level shortcut only when no required sections are defined.
        artifact_shortcut = False
        if not required_sections:
            artifact_shortcut = bool(self.belief_base.ask(artifact_spec.completion_condition))
        return CompletionState(
            artifact_complete=sections_complete if required_sections else artifact_shortcut,
            section_states=section_states,
        )

    def is_finished(self, planning_state: PlanningState) -> bool:
        return self.evaluate(planning_state).artifact_complete
