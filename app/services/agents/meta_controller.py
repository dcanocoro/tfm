# app/services/agents/meta_controller.py
from __future__ import annotations
from typing import List, Dict, Any, Optional
import random
from .agent_state import AgentState

class MetaController:
    def __init__(self, max_tokens: int = 4000):
        self.max_tokens = max_tokens

    def filter(self, state: AgentState, candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        allowed: List[Dict[str, Any]] = []
        for c in candidates:
            # Ejemplo: limitar acciones LLM si coste alto
            if state['meta']['cost_tokens'] > self.max_tokens * 0.9 and c['source'] == 'llm':
                continue
            allowed.append(c)
        return allowed

class DecisionArbiter:
    def __init__(self, priority: Dict[str, int]):
        self.priority = priority  # source -> prioridad (mayor = preferido)

    def decide(self, state: AgentState, candidates: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not candidates:
            return None
        # Selección: (prioridad planner, score, random)
        best = max(candidates, key=lambda c: (self.priority.get(c['source'], 0), c['score'], random.random()))
        return best