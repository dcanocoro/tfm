from typing import List, Dict, Any
import logging
from app.agent.memory.belief import BeliefBase
from app.agent.workbench.models import WorkbenchSnapshot, ActiveGoal, ConversationIntent

logger = logging.getLogger(__name__)

class WorkbenchSnapshotBuilder:
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base

    def build(self) -> WorkbenchSnapshot:
        """
        Queries the Workbench (and potentially World/Union) to build the snapshot.
        """
        # We query UNION to be safe, or just Workbench if we are strict.
        # Goals and Intent are in Workbench.
        
        snapshot = WorkbenchSnapshot()
        
        # 1. Active Goals
        snapshot.active_goals = self._fetch_active_goals()
        
        # 2. Intent
        snapshot.intent = self._fetch_intent()
        
        # 3. Focus, Gaps, Candidates (Stubs for Phase 1)
        
        return snapshot

    def _fetch_active_goals(self) -> List[ActiveGoal]:
        query = """
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?goal ?type ?prio ?state ?params
        WHERE {
            ?ctx a ex:DeliberativeContext ;
                 ex:hasActiveGoal ?goal .
            ?goal ex:goalType ?type ;
                  ex:priority ?prio ;
                  ex:goalState ?state .
            OPTIONAL { ?goal ex:paramsJSON ?params }
        }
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

    def _fetch_intent(self) -> ConversationIntent:
        query = """
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?summary ?risk
        WHERE {
            ?ctx a ex:DeliberativeContext ;
                 ex:hasIntent ?i .
            ?i ex:summary ?summary .
            OPTIONAL { ?i ex:riskLevel ?risk }
        }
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
