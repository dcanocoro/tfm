from typing import List, Optional
import json
import logging

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.workbench.models import ActiveGoal, ConversationIntent, WorkbenchSnapshot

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
        snapshot.intent = self._fetch_intent(context_uri)
        snapshot.active_draft_exists = self._has_draft_response()
        snapshot.has_final_answer, snapshot.active_response_type = self._fetch_final_answer_state()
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

    def _fetch_intent(self, context_uri: str) -> Optional[ConversationIntent]:
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?summary ?risk ?intent_type ?ticker
        WHERE {{
            <{context_uri}> a fin:DeliberativeContext ;
                 fin:conversationIntent ?i .
            OPTIONAL {{ ?i ex:summary ?summary }}
            OPTIONAL {{ ?i ex:riskLevel ?risk }}
            OPTIONAL {{ ?i ex:intentType ?intent_type }}
            OPTIONAL {{ ?i ex:focusTicker ?ticker }}
        }}
        LIMIT 1
        """
        rows = self.belief_base.select(query, target="workbench")
        if not rows:
            return None

        row = rows[0]
        return ConversationIntent(
            summary=row.get("summary") or "",
            risk_level=row.get("risk"),
            intent_type=row.get("intent_type"),
            normalized_intent_type=row.get("intent_type"),
            ticker=row.get("ticker"),
        )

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
