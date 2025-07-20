from typing import List, Dict, Any
from app.services.agents.agent_state import AgentState

class RuleBasedPlanner:
    source = "rule"

    def propose(self, state: AgentState) -> List[Dict[str, Any]]:
        if state.get("intent") != "compare_stocks":
            return []
        steps = {"fetch_financials", "normalize_metrics", "llm_explain"}
        executed = {h["name"] for h in state.get("history_steps", [])}
        remaining = steps - executed
        if not remaining:
            return []
        return [{
            "action": list(remaining)[0],
            "score": 0.5,
            "reason": "Paso sugerido por regla simple.",
            "source": self.source
        }]