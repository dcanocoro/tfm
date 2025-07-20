# app/services/agents/composite_planner.py
from typing import List, Dict, Any
from app.services.agents.agent_state import AgentState

class CompositePlanner:
    """
    Agrega múltiples planners y selecciona el mejor candidato.
    El primero con un candidato válido será elegido (por orden de prioridad).
    """
    def __init__(self, planners: List[Any]):
        self.planners = planners

    def plan_next_step(self, state: AgentState) -> Dict[str, Any]:
        for planner in self.planners:
            candidates = planner.propose(state)
            if candidates:
                best = max(candidates, key=lambda c: c.get("score", 0))
                return {
                    "next_step": best["action"],
                    "rationale": best.get("reason", ""),
                    "planner_source": best.get("source", planner.__class__.__name__),
                    "plan_confidence": best.get("score", None)
                }
        raise ValueError("No se pudo planificar ningún paso válido.")