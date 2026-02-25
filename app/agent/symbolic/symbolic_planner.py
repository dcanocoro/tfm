from __future__ import annotations

from dataclasses import dataclass, field
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.ontology import GOALS, GOAL_SPECS, OPERATORS, GoalSpec, OperatorSpec

logger = logging.getLogger(__name__)


@dataclass
class SymbolicPlanResult:
    """Result of planning step."""

    kind: str  # "action", "finish", "fail", "ask_user"
    selected_operator: Optional[OperatorSpec] = None
    valid_operators: List[OperatorSpec] = field(default_factory=list)
    answer: Optional[str] = None
    why: str = ""


# Higher number = higher priority.
PRIORITY_MAP = {
    "ExtractInvestorProfile": 100,
    "FormulateStrategy": 90,
    "ResolveFocusEntity": 85,
    "BuildUniverse": 80,
    "WebSearchCompany": 75,
    "AnalyzeUniverse": 70,
    "GenerateThesis": 60,
    "AskClarifyingQuestion": 10,
}


class SymbolicPlanner:
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base
        self.operators = OPERATORS
        self.goals = GOALS

    def plan(self, workbench_snapshot: Optional[Dict[str, Any]] = None) -> SymbolicPlanResult:
        active_goal, active_spec = self._get_active_goal(workbench_snapshot)
        goal_uri_by_type = self._goal_uri_map(workbench_snapshot)
        target_goal_id = None
        target_spec = None
        target_params: Dict[str, Any] = {}

        # Step A: goal checks (goal-driven).
        if active_goal and active_spec:
            target_goal_id, target_spec, target_params = self._resolve_target_goal(
                active_goal,
                active_spec,
                goal_uri_by_type,
            )

            if not target_goal_id or not target_spec:
                return SymbolicPlanResult(
                    kind="finish",
                    answer="Analysis complete. Active goal satisfied.",
                    why=f"Goal '{active_goal.get('goal_type')}' and its subgoals are satisfied.",
                )

        else:
            # Legacy fallback behavior if there are no active goals.
            all_goals_met = True
            missing_goals = []
            for goal in self.goals:
                is_met = self.belief_base.ask(goal["condition"])
                if not is_met:
                    all_goals_met = False
                    missing_goals.append(goal["id"])

            if all_goals_met:
                return SymbolicPlanResult(
                    kind="finish",
                    answer="Analysis complete. All goals satisfied.",
                    why="All legacy goals returned True.",
                )
        
        # Step B: generate candidates.
        valid_operators: List[OperatorSpec] = []
        for op in self.operators:
            if self.belief_base.ask(op.precondition):
                valid_operators.append(op)

        if not valid_operators:
            if target_goal_id:
                return SymbolicPlanResult(
                    kind="ask_user",
                    answer=self._clarifying_question(target_goal_id, target_params),
                    why=f"No executable operators available for active goal '{target_goal_id}'.",
                )
            return SymbolicPlanResult(
                kind="fail",
                answer="I cannot proceed. No valid actions available given current belief state.",
                why="No operator precondition met.",
            )

        # Step C: goal-conditioned scoring.
        bias = set(target_spec.operator_bias if target_spec else [])
        if target_goal_id and bias:
            if not any(op.id in bias for op in valid_operators):
                return SymbolicPlanResult(
                    kind="ask_user",
                    answer=self._clarifying_question(target_goal_id, target_params),
                    why=f"Planner is blocked for goal '{target_goal_id}': no candidates in operator_bias.",
                )

        def score(op: OperatorSpec) -> Tuple[int, str]:
            base = PRIORITY_MAP.get(op.id, 0)
            bonus = 1000 if op.id in bias else 0
            return base + bonus, op.id

        valid_operators.sort(key=score, reverse=True)
        selected_op = valid_operators[0]

        return SymbolicPlanResult(
            kind="action",
            selected_operator=selected_op,
            valid_operators=valid_operators,
            why=(
                f"Selected '{selected_op.id}' with score={score(selected_op)[0]} "
                f"from {len(valid_operators)} candidates"
            ),
        )

    def _get_active_goal(self, workbench_snapshot: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[GoalSpec]]:
        if not workbench_snapshot:
            return None, None

        goals = workbench_snapshot.get("active_goals") or []
        filtered = [g for g in goals if (g.get("state") or "Open") in {"Open", "InProgress"}]
        if not filtered:
            return None, None

        active_goal = sorted(filtered, key=lambda g: float(g.get("priority", 0.0)), reverse=True)[0]
        goal_type = active_goal.get("goal_type")
        return active_goal, GOAL_SPECS.get(goal_type)

    def _goal_uri_map(self, workbench_snapshot: Optional[Dict[str, Any]]) -> Dict[str, str]:
        goal_map: Dict[str, str] = {}
        if not workbench_snapshot:
            return goal_map
        for goal in workbench_snapshot.get("active_goals") or []:
            goal_type = goal.get("goal_type")
            goal_uri = goal.get("uri")
            if goal_type and goal_uri:
                goal_map[goal_type] = goal_uri
        return goal_map

    def _resolve_target_goal(
        self,
        active_goal: Dict[str, Any],
        active_spec: GoalSpec,
        goal_uri_by_type: Dict[str, str],
    ) -> Tuple[Optional[str], Optional[GoalSpec], Dict[str, Any]]:
        params = dict(active_goal.get("params") or {})

        for subgoal_id in active_spec.subgoals:
            sub_spec = GOAL_SPECS.get(subgoal_id)
            if not sub_spec:
                continue
            if self._is_goal_satisfied(sub_spec, params):
                self._set_goal_state(goal_uri_by_type.get(subgoal_id), "Satisfied")
                self._set_goal_state(active_goal.get("uri"), "InProgress")
                continue
            self._set_goal_state(goal_uri_by_type.get(subgoal_id), "Open")
            return subgoal_id, sub_spec, params

        if self._is_goal_satisfied(active_spec, params):
            self._set_goal_state(active_goal.get("uri"), "Satisfied")
            return None, None, params

        self._set_goal_state(active_goal.get("uri"), "InProgress")
        return active_spec.id, active_spec, params

    def _is_goal_satisfied(self, spec: GoalSpec, params: Dict[str, Any]) -> bool:
        query = spec.condition_template or spec.condition
        query = self._render_condition(query, params)
        if query is None:
            return False
        return self.belief_base.ask(query)

    def _render_condition(self, raw_query: str, params: Dict[str, Any]) -> Optional[str]:
        query = raw_query
        for key, value in (params or {}).items():
            safe = str(value).replace('"', '\\"')
            query = query.replace("{" + key + "}", safe)

        unresolved = re.findall(r"\{[A-Za-z_][A-Za-z0-9_]*\}", query)
        if unresolved:
            logger.debug("Unresolved condition placeholders: %s", unresolved)
            return None
        return query

    def _set_goal_state(self, goal_uri: Optional[str], state: str) -> None:
        if not goal_uri:
            return
        try:
            self.belief_base.update(
                f"""
                PREFIX fin: <http://fin-agent.org/ontology/>
                DELETE {{ <{goal_uri}> fin:goalState ?old }}
                INSERT {{ <{goal_uri}> fin:goalState "{state}" }}
                WHERE  {{ OPTIONAL {{ <{goal_uri}> fin:goalState ?old }} }}
                """,
                target="workbench",
            )
        except Exception as exc:
            logger.warning("Could not update goal state for %s: %s", goal_uri, exc)

    def _clarifying_question(self, goal_id: str, params: Dict[str, Any]) -> str:
        if goal_id == "ExplainCompany" and not params.get("ticker"):
            return "Que ticker o empresa quieres que analice?"
        if goal_id in {"UpdateProfile", "ProfileReady"}:
            return "Para ajustar el perfil, cual es tu tolerancia al riesgo (baja, media o alta)?"
        return "Necesito un poco mas de contexto para continuar. Que objetivo exacto quieres lograr?"
