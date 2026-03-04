from __future__ import annotations

import logging
from typing import Optional

from app.agent.symbolic.planning.state import PlanningState, TargetGoal
from app.agent.symbolic.workbench import WorkbenchAPI

logger = logging.getLogger(__name__)


class TransitionApplier:
    """Applies planner decisions to persistent control/workbench state."""

    def __init__(self, workbench_api: WorkbenchAPI):
        self.workbench_api = workbench_api

    def apply(self, decision_kind: str, planning_state: PlanningState, target: Optional[TargetGoal]) -> None:
        root_goal = planning_state.root_goal or {}
        root_uri = root_goal.get("uri")

        if decision_kind == "action":
            self._safe_set_goal_state(root_uri, "InProgress")
            self._safe_write_control_fact("ex:awaitingUserInput", False)
        elif decision_kind in {"ask_user", "fail"}:
            self._safe_set_goal_state(root_uri, "Blocked")
            self._safe_write_control_fact("ex:awaitingUserInput", True)
        elif decision_kind == "finish":
            self._safe_set_goal_state(root_uri, "Satisfied")
            self._safe_write_control_fact("ex:awaitingUserInput", False)

        self._safe_write_control_fact("ex:lastPlannerDecision", str(decision_kind))
        if target:
            self._safe_write_control_fact("ex:lastTargetGoal", target.goal_id)

    def _safe_set_goal_state(self, goal_uri: Optional[str], state: str) -> None:
        if not goal_uri:
            return
        try:
            self.workbench_api.set_goal_state(goal_uri, state)
        except Exception as exc:
            logger.warning("Could not set goal state (%s -> %s): %s", goal_uri, state, exc)

    def _safe_write_control_fact(self, predicate: str, value: object) -> None:
        try:
            self.workbench_api.write_control_fact(predicate, value)
        except Exception as exc:
            logger.warning("Could not write control fact %s=%s: %s", predicate, value, exc)
