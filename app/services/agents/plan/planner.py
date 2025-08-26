# app/services/agents/plan/unified_planner.py
from __future__ import annotations
import json
from typing import Dict, Any, List, Optional, Tuple

from app.services.agents.agent_state import AgentState
from app.services.agents.errors import PlanningError
from app.services.agents.llm_client.llm_client import LLMClient
from app.services.agents.plan.policy import PolicyGate, TERMINAL_PAIR

class Planner:
    """Orchestrates: PolicyGate → (LLM picks one verb+object)."""
    def __init__(self, gate: PolicyGate, llm: Optional[LLMClient] = None):
        self.gate = gate
        self.llm = llm or LLMClient()

    def plan_next_step(self, state: AgentState) -> Dict[str, Any]:
        immediate = self.gate.quick_decision(state)
        if immediate:
            v, o = immediate
            return _pack(v, o, {}, "policy decision", "policy", 1.0)

        candidates = self.gate.candidates(state)
        if not candidates:
            candidates = [TERMINAL_PAIR]

        verb, obj, args, rationale = self._llm_choose_one(state, candidates)
        if (verb, obj) not in candidates:
            verb, obj, args, rationale = *TERMINAL_PAIR, {}, "invalid choice → terminal"
        return _pack(verb, obj, args, rationale, "llm", 0.9)
        
    def _llm_choose_one(self, state: AgentState, candidates: List[Tuple[str, str]]) -> tuple[str, str, Dict[str, Any], str]:
        
        # 1. Extract intent and slots from state
        intent_info = state.get("derived", {}).get("intent", {}) or {}
        intent_name = intent_info.get("name")

        slots = state.get("inputs", {}).get("slots", {}) or {}

        answer_info = state.get("derived", {}).get("answer", {}) or {}
        last_answer = answer_info.get("text")

        # 2. Prepare payload for LLM
        payload = {
            "intent": intent_name,
            "slots": slots,
            "last_answer": last_answer,
            "candidates": [f"{v}.{o}" for v, o in candidates],
        }

        msgs = [
            {
                "role": "system",
                "content": (
                    "Pick ONE item from 'candidates' (format 'verb.object'). "
                    "If unsure, pick 'generate.answer'. "
                    "Return JSON {\"verb\":\"...\",\"object\":\"...\",\"args\":{},\"rationale\":\"...\"}."
                ),
            },
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ]

        # 3. Call LLM to choose one candidate
        try:
            resp = self.llm.chat(msgs, response_format={"type": "json_object"})
            data = json.loads(resp["message"].content)
            return (
                data.get("verb"),
                data.get("object"),
                data.get("args") or {},
                data.get("rationale") or ""
            )
        except Exception:
            v, o = TERMINAL_PAIR
            return v, o, {}, "planner error → terminal"


def _pack(verb: str, obj: str, args: Dict[str, Any], rationale: str, source: str, confidence: float) -> Dict[str, Any]:
    if not verb or not obj:
        raise PlanningError("Planner did not choose a verb/object.")
    return {
        "next_step": f"{verb}.{obj}",
        "verb": verb,
        "object": obj,
        "args": args,
        "rationale": rationale,
        "planner_source": source,
        "plan_confidence": confidence,
    }
