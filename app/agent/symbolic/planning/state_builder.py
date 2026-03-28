from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.knowledge_model import ARTIFACT_SPECS, GOAL_SPECS, resolve_artifact_spec
from app.agent.symbolic.knowledge_model.schema import ArtifactSpec, GoalSpec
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
        artifact_state, artifact_spec = self._active_artifact(workbench_snapshot, root_goal_spec)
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
        control_facts = dict((workbench_snapshot or {}).get("control_facts") or {})
        execution_history = list((workbench_snapshot or {}).get("execution_history") or [])
        params = dict((root_goal or {}).get("params") or {})
        activation = (workbench_snapshot or {}).get("activation") or {}
        intent_type = activation.get("goal_id") or (root_goal or {}).get("goal_type")
        return PlanningState(
            workbench_snapshot=workbench_snapshot,
            execution_history=list(execution_history or []),
            root_goal=root_goal,
            root_goal_spec=root_goal_spec,
            artifact_spec=artifact_spec,
            artifact_state=artifact_state,
            control_facts=control_facts,
            params=params,
            intent_type=intent_type,
            has_draft_answer=bool((workbench_snapshot or {}).get("active_draft_exists") is True),
            has_final_answer=bool((workbench_snapshot or {}).get("has_final_answer") is True),
            heuristic_value=float(getattr(heuristic_eval, "value", 0.0) or 0.0),
            heuristic_terms=getattr(heuristic_eval, "terms", None),
            sufficiency=sufficiency,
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

    def _active_artifact(
        self,
        workbench_snapshot: Optional[Dict[str, Any]],
        root_goal_spec: Optional[GoalSpec],
    ) -> Tuple[Optional[Dict[str, Any]], Optional[ArtifactSpec]]:
        artifact_state = (workbench_snapshot or {}).get("active_artifact")
        if artifact_state and artifact_state.get("artifact_type_id"):
            spec = ARTIFACT_SPECS.get(artifact_state["artifact_type_id"])
            if spec:
                return artifact_state, spec

        activation = (workbench_snapshot or {}).get("activation") or {}
        requested = activation.get("artifact_type")
        if requested:
            spec = ARTIFACT_SPECS.get(requested)
            if spec:
                return artifact_state, spec

        goal_id = root_goal_spec.id if root_goal_spec else None
        if root_goal_spec and not root_goal_spec.artifact_id:
            return artifact_state, None
        requested_default = root_goal_spec.artifact_id if root_goal_spec else None
        return artifact_state, resolve_artifact_spec(goal_id, requested_default)
