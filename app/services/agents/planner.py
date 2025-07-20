# app/services/agents/planner.py
from __future__ import annotations
from typing import List, Dict, Any, Tuple, Callable
import random
from .agent_state import AgentState
from .nodes import SUBWORKFLOWS


from app.services.agents.agent_state import AgentState


__all__ = [
    "RuleBasedPlanner", "EpsilonGreedyBandit", "PolicyPlanner", "MockLLM", "LLMPlanner"
]

# ---------------- Rule Based Planner -----------------
class RuleBasedPlanner:
    source = "rule"

    def propose(self, state: AgentState) -> List[Dict[str, Any]]:
        proposals: List[Dict[str, Any]] = []
        intent = state.get("intent")
        if intent == "compare_stocks":
            if not state["subworkflow_progress"].get("compare_stocks") and \
               not any(s['name'] == "fetch_financials" for s in state['history_steps']):
                proposals.append({
                    "action": "subworkflow:compare_stocks",
                    "score": 0.95,
                    "reason": "Flujo fijo para comparar acciones",
                    "source": self.source
                })
        return proposals

# --------------- Policy Planner (Bandit simple) ---------------
class EpsilonGreedyBandit:
    def __init__(self, epsilon: float = 0.2):
        self.epsilon = epsilon
        self.value_counts: Dict[str, Tuple[float, int]] = {}

    def select(self, actions: List[str]) -> str:
        unexplored = [a for a in actions if a not in self.value_counts]
        if unexplored:
            return random.choice(unexplored)
        if random.random() < self.epsilon:
            return random.choice(actions)
        return max(actions, key=lambda a: self.value_counts[a][0])

    def update(self, action: str, reward: float):
        value, n = self.value_counts.get(action, (0.0, 0))
        n += 1
        new_value = value + (reward - value) / n
        self.value_counts[action] = (new_value, n)


class PolicyPlanner:
    source = "policy"
    def __init__(self, bandit: EpsilonGreedyBandit):
        self.bandit = bandit

    def propose(self, state: AgentState) -> List[Dict[str, Any]]:
        intent = state.get("intent")
        if intent != "compare_stocks":
            return []
        remaining = [step for step in SUBWORKFLOWS[intent]
                     if not any(h["name"] == step for h in state["history_steps"])]
        if not remaining:
            return []
        chosen = self.bandit.select(remaining)
        return [{
            "action": chosen,
            "score": 0.6,
            "reason": "Bandit policy propone siguiente paso",
            "source": self.source
        }]

# --------------- LLM Planner (Mock) ------------------
class MockLLM:
    def __call__(self, prompt: str) -> str:
        lines = []
        for step in SUBWORKFLOWS.get("compare_stocks", []):
            score = round(random.uniform(0.4, 0.8), 2)
            lines.append(f"{step}|{score}|Razonamiento sintético")
        return "\n".join(lines)


class LLMPlanner:
    source = "llm"
    def __init__(self, llm: Callable[[str], str]):
        self.llm = llm

    def build_prompt(self, state: AgentState) -> str:
        executed = [h['name'] for h in state['history_steps']]
        remaining = [s for s in SUBWORKFLOWS.get(state.get('intent'), []) if s not in executed]
        return (
            "Eres un planificador. Devuelve lista step|score|reason para pasos restantes.\n"
            f"Ejecutados: {executed}\nRestantes: {remaining}\n"
        )

    def parse(self, response: str) -> List[Dict[str, Any]]:
        props = []
        for line in response.splitlines():
            parts = line.split("|")
            if len(parts) >= 2:
                step, score = parts[:2]
                reason = parts[2] if len(parts) > 2 else ""
                try:
                    sc = float(score)
                except ValueError:
                    continue
                props.append({
                    "action": step.strip(),
                    "score": sc,
                    "reason": reason.strip(),
                    "source": self.source
                })
        return props

    def propose(self, state: AgentState) -> List[Dict[str, Any]]:
        if state.get("intent") != "compare_stocks":
            return []
        prompt = self.build_prompt(state)
        raw = self.llm(prompt)
        candidates = self.parse(raw)
        executed = {h['name'] for h in state['history_steps']}
        return [c for c in candidates if c['action'] not in executed]
