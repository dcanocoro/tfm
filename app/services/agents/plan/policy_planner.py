from typing import List, Dict, Any
from app.services.agents.agent_state import AgentState

class PolicyPlanner:
    source = "policy"

    def propose(self, state: AgentState) -> List[Dict[str, Any]]:
        return []  # No implementado de momento
