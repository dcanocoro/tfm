from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.knowledge_model import GOAL_SPECS
from app.agent.symbolic.knowledge_model.schema import GoalSpec
from app.agent.symbolic.planning.heuristics import HeuristicEvaluation, HeuristicTerms
from app.agent.symbolic.planning.state import PlanningState
from app.agent.symbolic.planning.sufficiency_evaluator import SufficiencyState


class PlanningStateBuilder:
    """Builds a planning-only projection from workbench snapshot + runtime history."""

    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base

    def build(
        self,
        workbench_snapshot: Optional[Dict[str, Any]],
    ) -> PlanningState:
        root_goal, root_goal_spec = self._active_root_goal(workbench_snapshot)
        heuristic_raw = (workbench_snapshot or {}).get("heuristic")
        sufficiency_raw = (workbench_snapshot or {}).get("sufficiency")
        heuristic_eval = None
        if isinstance(heuristic_raw, dict):
            terms_raw = heuristic_raw.get("terms") or {}
            heuristic_eval = HeuristicEvaluation(
                value=float(heuristic_raw.get("value") or 0.0),
                terms=HeuristicTerms(**terms_raw),
            )
        else:
            heuristic_eval = heuristic_raw
        sufficiency = SufficiencyState(**sufficiency_raw) if isinstance(sufficiency_raw, dict) else sufficiency_raw
        execution_history = list((workbench_snapshot or {}).get("execution_history") or [])
        params = dict((root_goal or {}).get("params") or {})
        activation = (workbench_snapshot or {}).get("activation") or {}
        intent_type = activation.get("goal_id") or (root_goal or {}).get("goal_type")
        return PlanningState(
            workbench_snapshot=workbench_snapshot,
            execution_history=list(execution_history or []),
            root_goal=root_goal,
            root_goal_spec=root_goal_spec,
            params=params,
            intent_type=intent_type,
            has_draft_answer=bool((workbench_snapshot or {}).get("active_draft_exists") is True),
            has_final_answer=bool((workbench_snapshot or {}).get("has_final_answer") is True),
            heuristic_value=float(getattr(heuristic_eval, "value", 0.0) or 0.0),
            heuristic_terms=getattr(heuristic_eval, "terms", None),
            sufficiency=sufficiency,
            active_hypotheses=list((workbench_snapshot or {}).get("active_hypotheses") or []),
            open_gaps=list((workbench_snapshot or {}).get("open_gaps") or []),
            active_conflicts=list((workbench_snapshot or {}).get("active_conflicts") or []),
            invariant_violations=list((workbench_snapshot or {}).get("invariant_violations") or []),
        )

    def _active_root_goal(
        self,
        workbench_snapshot: Optional[Dict[str, Any]],
    ) -> Tuple[Optional[Dict[str, Any]], Optional[GoalSpec]]:
        if not workbench_snapshot:
            return None, None
        goals = workbench_snapshot.get("active_goals") or []
        openish = [g for g in goals if (g.get("state") or "Open") in {"Open", "InProgress", "Blocked"}]
        if not openish:
            return None, None
        root_goal = sorted(openish, key=lambda g: float(g.get("priority", 0.0)), reverse=True)[0]
        root_goal_spec = GOAL_SPECS.get(root_goal.get("goal_type"))
        return root_goal, root_goal_spec
