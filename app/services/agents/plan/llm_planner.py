from typing import List, Dict, Any
from app.services.agents.agent_state import AgentState


class LLMPlanner:
    source = "llm"

    def __init__(self, llm):
        self.llm = llm  # Debe ser una función que recibe un prompt y devuelve texto plano

    def propose(self, state: AgentState) -> List[Dict[str, Any]]:
        executed = {h["name"] for h in state.get("history_steps", [])}
        remaining = [s for s in ["fetch_financials", "normalize_metrics", "llm_explain"] if s not in executed]
        if not remaining:
            return []
        
        prompt = f"Ya se ejecutaron: {list(executed)}. ¿Qué paso sigue entre: {remaining}?"

        messages = [
            {"role": "system", "content": "Eres un planificador de pasos del agente."},
            {"role": "user", "content": prompt},
        ]

        response = self.llm.chat(messages)
        llm_reply = response["message"].content

        return [{
            "action": remaining[0],
            "score": 0.9,
            "reason": llm_reply.strip(),
            "source": self.source
        }]
