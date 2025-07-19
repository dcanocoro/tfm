# app/services/agents/learner.py
from __future__ import annotations
from typing import List, Dict, Any
from .agent_state import AgentState
from .planner import EpsilonGreedyBandit

class Learner:
    def __init__(self, bandit: EpsilonGreedyBandit):
        self.bandit = bandit
        self.logs: List[Dict[str, Any]] = []

    def compute_reward(self, state_before: AgentState, action: str, state_after: AgentState,
                       user_feedback: float = 0.0, self_eval: float = 0.5) -> float:
        """Reward lineal simple: combina feedback, auto-eval y penaliza coste tokens incremental."""
        tokens = state_after['meta']['cost_tokens'] - state_before['meta']['cost_tokens']
        reward = 0.6 * user_feedback + 0.3 * self_eval - 0.1 * (tokens / 1000.0)
        return reward

    def observe(self, state_before: AgentState, action: str, state_after: AgentState, reward: float):
        self.bandit.update(action, reward)
        self.logs.append({
            "state_before": state_before.snapshot(),
            "action": action,
            "state_after": state_after.snapshot(),
            "reward": reward
        })