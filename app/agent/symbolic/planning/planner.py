from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.epistemic.invariants import InvariantChecker
from app.agent.symbolic.knowledge_model import DELIBERATIVE_OPERATORS, OperatorSpec
from app.agent.symbolic.planning.candidate_selector import CandidateSelector
from app.agent.symbolic.planning.heuristics import HeuristicFunction
from app.agent.symbolic.planning.policies import HeuristicPolicy, PlannerPolicy, PolicyDecision
from app.agent.symbolic.planning.state import PlanningState
from app.agent.symbolic.planning.sufficiency_evaluator import SufficiencyEvaluator
from app.agent.symbolic.workbench.api import WorkbenchAPI


@dataclass
class SymbolicPlanResult:
    """Decision for a single planner step."""

    kind: str  # "action" | "fail"
    selected_operator: Optional[OperatorSpec] = None
    valid_operators: List[OperatorSpec] = field(default_factory=list)
    answer: Optional[str] = None
    why: str = ""
    decision: Dict[str, Any] = field(default_factory=dict)
    planning_state: Optional[PlanningState] = None
    state_summary: Dict[str, Any] = field(default_factory=dict)
    candidate_ops: List[str] = field(default_factory=list)
    focus_target: Optional[Dict[str, Any]] = None
    rejected_candidates_summary: List[str] = field(default_factory=list)


class SymbolicPlanner:
    """Planner coordinator. Builds state, selects candidates, and calls policy.

    The symbolic planner currently supports only two outcomes: execute an
    operator or fail. Successful termination happens by executing a finalizer.
    """

    def __init__(
        self,
        belief_base: BeliefBase,
        policy: Optional[PlannerPolicy] = None,
        operators: Optional[List[OperatorSpec]] = None,
        loop_guard_window: int = 8,
        loop_guard_max_repeats: int = 3,
    ) -> None:
        self.belief_base = belief_base
        self.operators = operators or DELIBERATIVE_OPERATORS
        self.operator_by_id = {op.id: op for op in self.operators}
        self.policy = policy or HeuristicPolicy()
        self.candidate_selector = CandidateSelector(
            belief_base=belief_base,
            operators=self.operators,
            loop_guard_window=loop_guard_window,
            loop_guard_max_repeats=loop_guard_max_repeats,
        )
        self.heuristic_function = HeuristicFunction()
        self.sufficiency_evaluator = SufficiencyEvaluator()
        self.invariant_checker = InvariantChecker(WorkbenchAPI(belief_base))

    async def aplan(self) -> SymbolicPlanResult:
        if not self.belief_base.ask(
            """
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK { ?ctx a fin:DeliberativeContext }
            """,
            target="workbench",
        ):
            return SymbolicPlanResult(
                kind="fail",
                answer="No deliberative context initialized.",
                why="Missing deliberative context in workbench.",
            )

        state = self._build_state()

        if state.sufficiency and state.sufficiency.sufficient:
            finalizer_candidates = self.candidate_selector.select(state, artifact_complete=True)
            finalizers = [op for op in finalizer_candidates if getattr(op, "sufficiency_required", False)]
            if not finalizers:
                return SymbolicPlanResult(
                    kind="fail",
                    answer="No finalizer available after sufficiency was reached.",
                    why="Sufficiency(W)=true but selector produced no finalizer candidate.",
                    planning_state=state,
                )
            policy_decision = await self.policy.adecide(
                candidate_operators=finalizers,
                context=self._policy_context(state),
            )
            validated = self._normalize_decision(policy_decision, finalizers)
            return self._to_plan_result(validated, finalizers, state)

        candidates = self.candidate_selector.select(state, artifact_complete=False)
        if not candidates:
            return SymbolicPlanResult(
                kind="fail",
                answer="no candidates",
                why="No executable operators available for current epistemic state.",
                planning_state=state,
            )

        policy_decision = await self.policy.adecide(
            candidate_operators=candidates,
            context=self._policy_context(state),
        )
        validated = self._normalize_decision(policy_decision, candidates)
        return self._to_plan_result(validated, candidates, state)

    def _build_state(self) -> PlanningState:
        return PlanningState(
            execution_history=self._fetch_execution_history(),
            heuristic=self.heuristic_function.evaluate(self.belief_base),
            sufficiency=self.sufficiency_evaluator.evaluate(self.belief_base),
            active_hypotheses=self._fetch_active_hypotheses(),
            open_gaps=self._fetch_open_gaps(),
            active_conflicts=self._fetch_active_conflicts(),
            invariant_violations=self.invariant_checker.check_all(self.belief_base),
        )

    def _policy_context(self, state: PlanningState) -> Dict[str, Any]:
        return {
            "execution_history": state.execution_history,
            "heuristic": state.heuristic,
            "sufficiency": state.sufficiency,
            "active_hypotheses": state.active_hypotheses,
            "open_gaps": state.open_gaps,
            "active_conflicts": state.active_conflicts,
            "invariant_violations": state.invariant_violations,
        }

    def _normalize_decision(
        self,
        decision: PolicyDecision,
        candidates: List[OperatorSpec],
    ) -> PolicyDecision:
        candidate_ids = {op.id for op in candidates}
        if decision.kind == "action" and decision.operator_id in candidate_ids:
            return decision
        return PolicyDecision(
            kind="fail",
            answer="invalid policy decision",
            why=(
                f"Policy returned invalid decision kind='{decision.kind}' "
                f"operator_id='{decision.operator_id}' for candidates={sorted(candidate_ids)}."
            ),
            raw_decision={
                "original": decision.raw_decision or {"kind": decision.kind, "operator_id": decision.operator_id},
                "valid_candidates": sorted(candidate_ids),
            },
        )

    def _to_plan_result(
        self,
        decision: PolicyDecision,
        valid_operators: List[OperatorSpec],
        planning_state: PlanningState,
    ) -> SymbolicPlanResult:
        selected = None
        if decision.operator_id:
            selected = next((op for op in valid_operators if op.id == decision.operator_id), None)
            if not selected:
                selected = self.operator_by_id.get(decision.operator_id)
        return SymbolicPlanResult(
            kind=decision.kind,
            selected_operator=selected,
            valid_operators=valid_operators,
            answer=decision.answer,
            why=decision.why,
            decision=decision.raw_decision or {"kind": decision.kind, "operator_id": decision.operator_id},
            planning_state=planning_state,
            state_summary=self._state_summary(planning_state),
            candidate_ops=[op.id for op in valid_operators],
            rejected_candidates_summary=[],
        )

    def _state_summary(self, planning_state: PlanningState) -> Dict[str, Any]:
        sufficiency = planning_state.sufficiency
        heuristic = planning_state.heuristic
        return {
            "history_len": len(planning_state.execution_history),
            "active_hypotheses": len(planning_state.active_hypotheses),
            "open_gaps": len(planning_state.open_gaps),
            "active_conflicts": len(planning_state.active_conflicts),
            "invariants": len(planning_state.invariant_violations),
            "sufficient": bool(sufficiency.sufficient) if sufficiency else False,
            "failing_condition": sufficiency.failing_condition if sufficiency else None,
            "heuristic_value": heuristic.value if heuristic else None,
        }

    def _fetch_execution_history(self) -> List[str]:
        query = """
        PREFIX ex: <http://fin-agent.org/memory/>
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?operator_id ?idx WHERE {
            ?ctx a fin:DeliberativeContext ;
                 ex:hasExecutionStep ?step .
            ?step ex:operatorId ?operator_id ;
                  ex:stepIndex ?idx .
        }
        ORDER BY ASC(?idx)
        """
        rows = self.belief_base.select(query, target="workbench")
        return [str(row["operator_id"]) for row in rows if row.get("operator_id")]

    def _fetch_active_hypotheses(self) -> List[dict]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?content ?confidence ?status WHERE {
            ?uri a fin:EpistemicHypothesis ;
                 fin:content ?content ;
                 fin:status ?status .
            OPTIONAL { ?uri fin:confidence ?confidence }
            FILTER(STR(?status) IN ("Open", "Supported", "Uncertain", "Challenged"))
        }
        ORDER BY DESC(?confidence) ?uri
        """
        rows = self.belief_base.select(query, target="workbench")
        return [
            {
                "uri": row.get("uri"),
                "content": row.get("content"),
                "confidence": float(row.get("confidence") or 0.0),
                "status": row.get("status"),
            }
            for row in rows
        ]

    def _fetch_open_gaps(self) -> List[dict]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?description ?criticality ?status WHERE {
            ?uri a fin:EpistemicGap ;
                 fin:description ?description ;
                 fin:criticality ?criticality ;
                 fin:status ?status .
            FILTER(STR(?status) = "Open")
        }
        ORDER BY ?criticality ?uri
        """
        return [dict(row) for row in self.belief_base.select(query, target="workbench")]

    def _fetch_active_conflicts(self) -> List[dict]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?description ?severity ?status WHERE {
            ?uri a fin:EpistemicConflict ;
                 fin:description ?description ;
                 fin:severity ?severity ;
                 fin:status ?status .
            FILTER(STR(?status) = "Active")
        }
        ORDER BY ?severity ?uri
        """
        return [dict(row) for row in self.belief_base.select(query, target="workbench")]
