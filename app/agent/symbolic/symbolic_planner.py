from __future__ import annotations

from dataclasses import dataclass, field
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.knowledge_model import GOALS, GOAL_SPECS, OPERATORS, GoalSpec, OperatorSpec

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
    "AnswerDirectly": 68,
    "WebSearchGeneral": 62,
    "Synthesize": 72,
    "FinalizeAnswer": 66,
    "AskClarifyingQuestion": 10,
}

COST_PENALTY_MAP = {
    "AnswerDirectly": 0,
    "Synthesize": 2,
    "FinalizeAnswer": 1,
    "WebSearchGeneral": 4,
    "WebSearchCompany": 4,
    "GenerateThesis": 6,
}


class SymbolicPlanner:
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base
        self.operators = OPERATORS
        self.goals = GOALS

    def plan(
        self,
        workbench_snapshot: Optional[Dict[str, Any]] = None,
        execution_history: Optional[List[str]] = None,
    ) -> SymbolicPlanResult:
        history = execution_history or []
        active_goal, active_spec = self._get_active_goal(workbench_snapshot)
        goal_uri_by_type = self._goal_uri_map(workbench_snapshot)
        target_goal_id = None
        target_spec = None
        target_params: Dict[str, Any] = {}

        if active_goal and active_spec:
            target_goal_id, target_spec, target_params = self._resolve_target_goal(
                active_goal,
                active_spec,
                goal_uri_by_type,
            )
            if not target_goal_id or not target_spec:
                answer = self._read_terminal_answer(active_goal.get("goal_type"), target_params)
                return SymbolicPlanResult(
                    kind="finish",
                    answer=answer or "Goal satisfied.",
                    why=f"Goal '{active_goal.get('goal_type')}' and subgoals are satisfied.",
                )
        else:
            all_goals_met = True
            for goal in self.goals:
                if not self.belief_base.ask(goal["condition"]):
                    all_goals_met = False
                    break
            if all_goals_met:
                answer = self._read_terminal_answer("ThesisGenerated", {})
                return SymbolicPlanResult(
                    kind="finish",
                    answer=answer or "Analysis complete.",
                    why="All legacy goals returned True.",
                )

        valid_operators = [op for op in self.operators if self.belief_base.ask(op.precondition)]
        if not valid_operators:
            if target_goal_id:
                self._set_goal_state(self._goal_uri_for(target_goal_id, active_goal, goal_uri_by_type), "Blocked")
                return SymbolicPlanResult(
                    kind="ask_user",
                    answer=self._clarifying_question(target_goal_id, target_params),
                    why=f"No executable operators for goal '{target_goal_id}'. Marked as Blocked.",
                )
            return SymbolicPlanResult(
                kind="fail",
                answer="I cannot proceed. No valid actions available given current belief state.",
                why="No operator precondition met.",
            )

        bias = set(target_spec.operator_bias if target_spec else [])
        candidate_operators = valid_operators
        if target_goal_id and bias:
            candidate_operators = [op for op in valid_operators if op.id in bias]
            if not candidate_operators:
                self._set_goal_state(self._goal_uri_for(target_goal_id, active_goal, goal_uri_by_type), "Blocked")
                return SymbolicPlanResult(
                    kind="ask_user",
                    answer=self._clarifying_question(target_goal_id, target_params),
                    why=f"Planner blocked for goal '{target_goal_id}': no feasible operator in operator_bias.",
                )

        non_clarifying = [op for op in candidate_operators if op.id != "AskClarifyingQuestion"]
        if non_clarifying:
            candidate_operators = non_clarifying

        def repetition_penalty(op_id: str) -> int:
            recent = history[-6:]
            return sum(1 for executed in recent if executed == op_id) * 7

        def score(op: OperatorSpec) -> Tuple[int, int, str]:
            base = PRIORITY_MAP.get(op.id, 0)
            bias_bonus = 18 if op.id in bias else 0
            rep_penalty = repetition_penalty(op.id)
            cost_penalty = COST_PENALTY_MAP.get(op.id, 0)
            total = base + bias_bonus - rep_penalty - cost_penalty
            return total, base, op.id

        candidate_operators.sort(key=score, reverse=True)
        selected_op = candidate_operators[0]
        if target_goal_id:
            self._set_goal_state(self._goal_uri_for(target_goal_id, active_goal, goal_uri_by_type), "InProgress")

        return SymbolicPlanResult(
            kind="action",
            selected_operator=selected_op,
            valid_operators=candidate_operators,
            why=(
                f"Selected '{selected_op.id}' with score={score(selected_op)[0]} "
                f"from {len(candidate_operators)} feasible candidates"
            ),
        )

    def _get_active_goal(self, workbench_snapshot: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[GoalSpec]]:
        if not workbench_snapshot:
            return None, None

        goals = workbench_snapshot.get("active_goals") or []
        filtered = [g for g in goals if (g.get("state") or "Open") in {"Open", "InProgress", "Blocked"}]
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

    def _goal_uri_for(
        self,
        goal_id: str,
        active_goal: Optional[Dict[str, Any]],
        goal_uri_by_type: Dict[str, str],
    ) -> Optional[str]:
        if active_goal and active_goal.get("goal_type") == goal_id:
            return active_goal.get("uri")
        return goal_uri_by_type.get(goal_id)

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
                continue
            self._set_goal_state(goal_uri_by_type.get(subgoal_id), "Open")
            self._set_goal_state(active_goal.get("uri"), "InProgress")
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

    def _read_terminal_answer(self, goal_id: Optional[str], params: Dict[str, Any]) -> Optional[str]:
        if goal_id in {"AnswerUser", "ExplainCompany"}:
            rows = self.belief_base.select(
                """
                PREFIX fin: <http://fin-agent.org/ontology/>
                PREFIX ex: <http://fin-agent.org/memory/>
                SELECT ?content WHERE {
                    ?s a ex:Session ; ex:hasAnswer ?a .
                    ?a a fin:AgentResponse ;
                       fin:answerStatus ?status ;
                       fin:answerContent ?content .
                    FILTER(STR(?status) = "Delivered")
                } LIMIT 1
                """,
                target="world",
            )
            if rows:
                return rows[0].get("content")

        if goal_id == "ThesisGenerated":
            rows = self.belief_base.select(
                """
                PREFIX fin: <http://fin-agent.org/ontology/>
                PREFIX ex: <http://fin-agent.org/memory/>
                SELECT ?content WHERE {
                    ?s a ex:Session ; ex:hasThesis ?t .
                    ?t a fin:InvestmentThesis ;
                       fin:thesisStatus ?status ;
                       fin:thesisContent ?content .
                    FILTER(STR(?status) = "Finalized")
                } LIMIT 1
                """,
                target="world",
            )
            if rows:
                return rows[0].get("content")
        return None

    def _clarifying_question(self, goal_id: str, params: Dict[str, Any]) -> str:
        if goal_id == "ExplainCompany" and not params.get("ticker"):
            return "Que ticker o empresa quieres que analice?"
        if goal_id in {"UpdateProfile", "ProfileReady"}:
            return "Para ajustar el perfil, cual es tu tolerancia al riesgo (baja, media o alta)?"
        return "Necesito un poco mas de contexto para continuar. Que objetivo exacto quieres lograr?"
