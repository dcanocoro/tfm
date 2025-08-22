# app/services/agents/plan/unified_planner.py
from __future__ import annotations
import json
from typing import Dict, Any, List, Optional

from app.services.agents.agent_state import AgentState
from app.services.agents.errors import PlanningError
from app.services.agents.llm_client.llm_client import LLMClient
from app.services.agents.plan.policy import PolicyGate, TERMINAL_ACTION

class Planner:
    """Orchestrates: PolicyGate → (LLM choose one)."""
    def __init__(self, gate: PolicyGate, llm: Optional[LLMClient] = None):
        self.gate = gate
        self.llm = llm or LLMClient()

    def plan_next_step(self, state: AgentState) -> Dict[str, Any]:
        """
        Plan the next step based on the current state.
        Checks if any policy applies. Otherwise, calls the LLM.
        """
        # 1) quick decisions (fallback intent, last step)
        immediate = self.gate.quick_decision(state)
        if immediate:
            return _pack(immediate, {}, "policy decision", "policy", 1.0)

        # 2) candidate set under policy
        candidates = self.gate.candidates(state)
        if not candidates:
            candidates = [TERMINAL_ACTION]

        # 3) LLM chooses ONE
        choice, args, rationale = self._llm_choose_one(state, candidates)
        if choice not in candidates:
            choice, args, rationale = TERMINAL_ACTION, {}, "invalid choice → terminal"
        return _pack(choice, args, rationale, "llm", 0.9)

    def _llm_choose_one(self, state: AgentState, candidates: List[str]) -> tuple[str, Dict[str, Any], str]:
        """
        Chooses one action from the candidates using the LLM.
        From the state, it uses the intent and its slots, the last answer and a set of candidate actions
        to construct a prompt for the LLM.

        """
        payload = {
            "intent": state.get("intent"),
            "slots": state.get("slots", {}),
            "last_answer": state.get("last_answer"),
            "candidates": candidates,
        }
        msgs = [
            {"role": "system",
             "content": "Pick ONE action from 'candidates'. If unsure, pick 'generate.answer'. "
                        "Return JSON {\"action\":..., \"args\":{}, \"rationale\":\"...\"}."},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ]
        try:
            resp = self.llm.chat(msgs, response_format={"type": "json_object"})
            data = json.loads(resp["message"].content)
            return data.get("action"), data.get("args") or {}, data.get("rationale") or ""
        except Exception:
            return TERMINAL_ACTION, {}, "planner error → terminal"

def _pack(choice: str, args: Dict[str, Any], rationale: str, source: str, confidence: float) -> Dict[str, Any]:
    """Packages the planning decision into a standardized format."""
    if not choice:
        raise PlanningError("Planner did not choose an action.")
    return {
        "next_step": choice,
        "args": args,
        "rationale": rationale,
        "planner_source": source,
        "plan_confidence": confidence,
    }
