from typing import List, Optional
import json
import logging

from app.agent.common.memory.belief import BeliefBase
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

    def build(self) -> WorkbenchSnapshot:
        snapshot = WorkbenchSnapshot()

        context_uri = self._get_context_uri()
        if not context_uri:
            return snapshot

        snapshot.active_goals = self._fetch_active_goals(context_uri)
        snapshot.activation = self._fetch_goal_activation(context_uri)
        snapshot.latest_user_message = self._fetch_latest_user_message(context_uri)
        snapshot.active_draft_exists = self._has_draft_response()
        snapshot.has_final_answer, snapshot.active_response_type = self._fetch_final_answer_state()
        snapshot.active_artifact = self._fetch_active_artifact(context_uri)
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
            ?a a fin:AgentResponse ;
               fin:answerStatus ?status .
            FILTER(STR(?status) = "Draft")
        }
        """
        return self.belief_base.ask(query, target="workbench")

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

    def _fetch_active_artifact(self, context_uri: str) -> Optional[ActiveArtifact]:
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?art ?type_id ?completion ?max_depth ?sec ?sec_id ?sec_label ?sec_required ?sec_status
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
                         ex:sectionStatus ?sec_status .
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
            sections.append(
                ArtifactSectionState(
                    id=sec_id,
                    label=row.get("sec_label") or sec_id,
                    required=required_raw in {"1", "true", "yes"},
                    status=row.get("sec_status") or "pending",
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
