from typing import List, Dict, Any
import logging
from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.workbench.models import WorkbenchSnapshot, ActiveGoal, ConversationIntent

logger = logging.getLogger(__name__)

class WorkbenchSnapshotBuilder:
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base

    def build(self) -> WorkbenchSnapshot:
        """
        Queries the Workbench (and potentially World/Union) to build the snapshot.
        Phase 2: Strict separation.
        1. Get Context URI from World (Session -> Context)
        2. Query Workbench using that Context URI.
        """
        snapshot = WorkbenchSnapshot()
        
        context_uri = self._get_context_uri()
        if not context_uri:
            # If no context linked in World, we assume empty/fresh state or error.
            # For resilience, return empty snapshot.
            return snapshot

        # 1. Active Goals
        snapshot.active_goals = self._fetch_active_goals(context_uri)
        
        # 2. Intent
        snapshot.intent = self._fetch_intent(context_uri)
        
        # 3. Focus, Gaps, Candidates (Stubs for Phase 1/2)
        
        return snapshot

    def _get_context_uri(self) -> str:
        """
        Fetches the DeliberativeContext URI linked to the current Session in WORLD.
        """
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
        SELECT ?goal ?type ?prio ?state ?params
        WHERE {{
            <{context_uri}> a ex:DeliberativeContext ;
                 ex:hasActiveGoal ?goal .
            ?goal ex:goalType ?type ;
                  ex:priority ?prio ;
                  ex:goalState ?state .
            OPTIONAL {{ ?goal ex:paramsJSON ?params }}
        }}
        """
        rows = self.belief_base.select(query, target="workbench")
        goals = []
        for r in rows:
            try:
                g = ActiveGoal(
                    id=r["goal"].split("/")[-1], # simple id extract
                    goal_type=r["type"],
                    priority=float(r["prio"]),
                    state=r["state"],
                    params={} 
                )
                if r.get("params"):
                    import json
                    g.params = json.loads(r["params"])
                goals.append(g)
            except Exception as e:
                logger.error(f"Failed to parse goal row: {e}")
        
        # Sort by priority desc
        goals.sort(key=lambda x: x.priority, reverse=True)
        return goals

    def _fetch_intent(self, context_uri: str) -> ConversationIntent:
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?summary ?risk
        WHERE {{
            <{context_uri}> a ex:DeliberativeContext ;
                 ex:hasIntent ?i .
            ?i ex:summary ?summary .
            OPTIONAL {{ ?i ex:riskLevel ?risk }}
        }}
        LIMIT 1
        """
        rows = self.belief_base.select(query, target="workbench")
        if not rows:
            return None
            
        r = rows[0]
        # Fetch sectors separately or use GROUP_CONCAT in Phase 2
        # Simple separate query for sectors of this intent
        # For now, just basic fields
        return ConversationIntent(
            summary=r["summary"],
            risk_level=r.get("risk")
        )
