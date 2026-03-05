from __future__ import annotations

from typing import Optional

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.planning.state import PlanningState, TargetGoal


class FocusResolver:
    """Resolves a single active root goal. No subgoal traversal."""

    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base

    def resolve(self, planning_state: PlanningState) -> Optional[TargetGoal]:
        root_goal = planning_state.root_goal
        root_spec = planning_state.root_goal_spec
        if not root_goal or not root_spec:
            return None

        return TargetGoal(
            goal_id=root_spec.id,
            spec=root_spec,
            params=dict(planning_state.params or {}),
            root_goal_uri=root_goal.get("uri"),
            root_goal_id=root_spec.id,
            is_root=True,
        )
