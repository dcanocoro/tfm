from typing import List, Optional
import json
import logging

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.epistemic.invariants import InvariantChecker, InvariantViolation
from app.agent.symbolic.epistemic.registry import REGISTRY
from app.agent.symbolic.planning.heuristics import HeuristicFunction
from app.agent.symbolic.planning.sufficiency_evaluator import SufficiencyEvaluator
from app.agent.symbolic.workbench.api import WorkbenchAPI
from app.agent.symbolic.workbench.api import CONTROL_FACT_PREDICATES
from app.agent.symbolic.workbench.models import (
    ActiveArtifact,
    ActiveGoal,
    ArtifactSectionState,
    GoalActivationMeta,
    WorkbenchSnapshot,
)

logger = logging.getLogger(__name__)


class WorkbenchSnapshotBuilder:
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base
        self.heuristic = HeuristicFunction()
        self.sufficiency = SufficiencyEvaluator()
        self.invariant_checker = InvariantChecker(WorkbenchAPI(belief_base))

    def build(self) -> WorkbenchSnapshot:
        snapshot = WorkbenchSnapshot()

        context_uri = self._get_context_uri()
        if not context_uri:
            return snapshot

        snapshot.active_goals = self._fetch_active_goals(context_uri)
        snapshot.activation = self._fetch_goal_activation(context_uri)
        snapshot.latest_user_message = self._fetch_latest_user_message(context_uri)
        snapshot.control_facts = self._fetch_control_facts(context_uri)
        snapshot.execution_history = self._fetch_execution_history(context_uri)
        snapshot.active_draft_exists = self._has_draft_response()
        snapshot.has_final_answer, snapshot.active_response_type = self._fetch_final_answer_state()
        snapshot.active_artifact = self._fetch_active_artifact(context_uri)
        snapshot.heuristic = self.heuristic.evaluate(self.belief_base)
        snapshot.sufficiency = self.sufficiency.evaluate(self.belief_base)
        snapshot.epistemic_summary = self._epistemic_summary()
        snapshot.invariant_violations = self.invariant_checker.check_all(self.belief_base)
        return snapshot

    def _get_context_uri(self) -> Optional[str]:
        session_uri = self.belief_base.get_session_uri()
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?ctx WHERE {{ <{session_uri}> ex:hasDeliberativeContext ?ctx }} LIMIT 1
        """
        rows = self.belief_base.select(query, target="world")
        if rows:
            return rows[0]["ctx"]
        return None

    def _fetch_active_goals(self, context_uri: str) -> List[ActiveGoal]:
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?goal ?type ?prio ?state ?params ?ticker
        WHERE {{
            <{context_uri}> a fin:DeliberativeContext ;
                 fin:activeGoals ?goal .
            ?goal fin:goalType ?type ;
                  fin:priority ?prio ;
                  fin:goalState ?state .
            OPTIONAL {{ ?goal ex:paramsJSON ?params }}
            OPTIONAL {{ ?goal ex:focusTicker ?ticker }}
        }}
        """
        rows = self.belief_base.select(query, target="workbench")
        goals: List[ActiveGoal] = []
        for row in rows:
            params = {}
            try:
                if row.get("params"):
                    params = json.loads(row["params"])
            except Exception:
                logger.warning("Failed to parse goal params JSON for %s", row.get("goal"))

            if row.get("ticker") and "ticker" not in params:
                params["ticker"] = row["ticker"]

            goals.append(
                ActiveGoal(
                    id=row["goal"].split("/")[-1],
                    uri=row["goal"],
                    goal_type=row["type"],
                    priority=float(row["prio"]),
                    state=row["state"],
                    params=params,
                )
            )

        goals.sort(key=lambda x: x.priority, reverse=True)
        return goals

    def _fetch_goal_activation(self, context_uri: str) -> Optional[GoalActivationMeta]:
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?goal_id ?summary ?artifact_type ?ambiguous ?confidence
        WHERE {{
            OPTIONAL {{ <{context_uri}> ex:activationGoalId ?goal_id }}
            OPTIONAL {{ <{context_uri}> ex:activationSummary ?summary }}
            OPTIONAL {{ <{context_uri}> ex:activationArtifactType ?artifact_type }}
            OPTIONAL {{ <{context_uri}> ex:activationAmbiguous ?ambiguous }}
            OPTIONAL {{ <{context_uri}> ex:activationConfidence ?confidence }}
        }}
        LIMIT 1
        """
        rows = self.belief_base.select(query, target="workbench")
        if not rows:
            return None

        row = rows[0]
        confidence = row.get("confidence")
        parsed_confidence = None
        if confidence is not None:
            try:
                parsed_confidence = float(confidence)
            except Exception:
                parsed_confidence = None
        ambiguous_raw = str(row.get("ambiguous") or "false").strip().lower()
        return GoalActivationMeta(
            goal_id=row.get("goal_id"),
            summary=row.get("summary"),
            artifact_type=row.get("artifact_type"),
            ambiguous=ambiguous_raw in {"1", "true", "yes"},
            confidence=parsed_confidence,
        )

    def _fetch_latest_user_message(self, context_uri: str) -> Optional[str]:
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?text WHERE {{
          <{context_uri}> ex:latestUserMessage ?m .
          ?m ex:text ?text .
        }} LIMIT 1
        """
        rows = self.belief_base.select(query, target="workbench")
        if not rows:
            return None
        return rows[0].get("text")

    def _has_draft_response(self) -> bool:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        ASK {
            ?d a fin:AgentResponse ;
               fin:answerStatus "Draft" .
        }
        """
        return bool(self.belief_base.ask(query, target="world"))

    def _fetch_final_answer_state(self) -> tuple[bool, Optional[str]]:
        query = """
        PREFIX ex: <http://fin-agent.org/memory/>
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?response_type WHERE {
            ?s a ex:Session ; ex:hasAnswer ?a .
            ?a a fin:AgentResponse ;
               fin:answerStatus ?status .
            OPTIONAL { ?a fin:responseType ?response_type }
            FILTER(STR(?status) = "Delivered")
        } LIMIT 1
        """
        rows = self.belief_base.select(query, target="world")
        if not rows:
            return False, None
        return True, rows[0].get("response_type")

    def _fetch_control_facts(self, context_uri: str) -> dict:
        predicate_filter = ", ".join(f"<{str(p)}>" for p in CONTROL_FACT_PREDICATES)
        query = f"""
        SELECT ?p ?v WHERE {{
            {{
                <{context_uri}> ?p ?v .
            }}
            UNION
            {{
                <{context_uri}> <http://fin-agent.org/memory/hasControlScope> ?scope .
                ?scope ?p ?v .
            }}
            FILTER(?p IN ({predicate_filter}))
        }}
        """
        rows = self.belief_base.select(query, target="workbench")
        facts: dict = {}
        for row in rows:
            pred_uri = row.get("p") or ""
            local = self._predicate_local_name(pred_uri)
            facts[local] = self._parse_literal_value(row.get("v"))
        return facts

    def _predicate_local_name(self, predicate_uri: str) -> str:
        if "#" in predicate_uri:
            return predicate_uri.rsplit("#", 1)[-1]
        if "/" in predicate_uri:
            return predicate_uri.rsplit("/", 1)[-1]
        return predicate_uri

    def _parse_literal_value(self, raw: Optional[str]):
        if raw is None:
            return None
        normalized = str(raw).strip()
        lowered = normalized.lower()
        if lowered in {"true", "false"}:
            return lowered == "true"
        return normalized

    def _fetch_active_artifact(self, context_uri: str) -> Optional[ActiveArtifact]:
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?art ?type_id ?completion ?max_depth ?sec ?sec_id ?sec_label ?sec_required ?sec_completion
        WHERE {{
            OPTIONAL {{
                <{context_uri}> fin:activeArtifact ?art .
                ?art ex:artifactTypeId ?type_id .
                OPTIONAL {{ ?art ex:completionCondition ?completion }}
                OPTIONAL {{ ?art ex:maxDepthHint ?max_depth }}
                OPTIONAL {{
                    ?art ex:hasSection ?sec .
                    ?sec ex:sectionId ?sec_id ;
                         ex:sectionLabel ?sec_label ;
                         ex:sectionRequired ?sec_required ;
                         ex:sectionCompletionCondition ?sec_completion .
                }}
            }}
        }}
        """
        rows = self.belief_base.select(query, target="workbench")
        if not rows:
            return None

        seed = rows[0]
        artifact_uri = seed.get("art")
        artifact_type = seed.get("type_id")
        if not artifact_uri or not artifact_type:
            return None

        sections: List[ArtifactSectionState] = []
        seen: set[str] = set()
        for row in rows:
            sec_id = row.get("sec_id")
            if not sec_id or sec_id in seen:
                continue
            required_raw = str(row.get("sec_required") or "false").strip().lower()
            completion_condition = row.get("sec_completion")
            is_complete = bool(self.belief_base.ask(completion_condition)) if completion_condition else False
            sections.append(
                ArtifactSectionState(
                    id=sec_id,
                    label=row.get("sec_label") or sec_id,
                    required=required_raw in {"1", "true", "yes"},
                    status="complete" if is_complete else "missing",
                )
            )
            seen.add(sec_id)

        max_depth_value = None
        if seed.get("max_depth") is not None:
            try:
                max_depth_value = int(float(seed["max_depth"]))
            except Exception:
                max_depth_value = None

        return ActiveArtifact(
            uri=artifact_uri,
            artifact_type_id=artifact_type,
            completion_condition=seed.get("completion"),
            max_depth_hint=max_depth_value,
            sections=sections,
        )

    def _fetch_execution_history(self, context_uri: str) -> List[str]:
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?operator_id ?idx WHERE {{
            <{context_uri}> ex:hasExecutionStep ?step .
            ?step ex:operatorId ?operator_id ;
                  ex:stepIndex ?idx .
        }}
        ORDER BY ASC(?idx)
        """
        rows = self.belief_base.select(query, target="workbench")
        history: List[str] = []
        for row in rows:
            op_id = row.get("operator_id")
            if op_id:
                history.append(str(op_id))
        return history

    def _epistemic_summary(self) -> dict[str, int]:
        summary: dict[str, int] = {}
        for spec in REGISTRY.iter_specs():
            summary[spec.type_id] = self.belief_base.count(
                f"SELECT (COUNT(?node) AS ?count) WHERE {{ ?node a <{spec.rdf_class.replace('fin:', 'http://fin-agent.org/ontology/')}> . }}",
                target="workbench",
            )
        return summary
