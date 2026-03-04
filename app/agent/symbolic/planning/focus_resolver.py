from __future__ import annotations

import logging
import re
from typing import Dict, Optional

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.knowledge_model import GOAL_SPECS
from app.agent.symbolic.planning.state import PlanningState, TargetGoal

logger = logging.getLogger(__name__)


class FocusResolver:
    """Resolves the current target goal using virtual subgoal traversal."""

    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base

    def resolve(self, planning_state: PlanningState) -> Optional[TargetGoal]:
        root_goal = planning_state.root_goal
        root_spec = planning_state.root_goal_spec
        if not root_goal or not root_spec:
            return None

        params = dict(planning_state.params or {})
        for subgoal_id in root_spec.subgoals:
            sub_spec = GOAL_SPECS.get(subgoal_id)
            if not sub_spec:
                continue
            if self._is_goal_satisfied(sub_spec.condition_template or sub_spec.condition, params):
                continue
            return TargetGoal(
                goal_id=sub_spec.id,
                spec=sub_spec,
                params=params,
                root_goal_uri=root_goal.get("uri"),
                root_goal_id=root_spec.id,
                is_root=False,
            )

        return TargetGoal(
            goal_id=root_spec.id,
            spec=root_spec,
            params=params,
            root_goal_uri=root_goal.get("uri"),
            root_goal_id=root_spec.id,
            is_root=True,
        )

    def _is_goal_satisfied(self, raw_query: str, params: Dict[str, object]) -> bool:
        rendered = self._render_condition(raw_query, params)
        if rendered is None:
            return False
        return self.belief_base.ask(rendered)

    def _render_condition(self, raw_query: str, params: Dict[str, object]) -> Optional[str]:
        query = raw_query
        for key, value in (params or {}).items():
            safe = str(value).replace('"', '\\"')
            query = query.replace("{" + key + "}", safe)
        unresolved = re.findall(r"\{[A-Za-z_][A-Za-z0-9_]*\}", query)
        if unresolved:
            logger.debug("Unresolved condition placeholders: %s", unresolved)
            return None
        return query
