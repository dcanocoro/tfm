from __future__ import annotations
from dataclasses import dataclass
from typing import Optional, Dict, Any
import json

from app.services.agents.agent_state import AgentState
from app.services.agents.llm_client.llm_client import LLMClient


@dataclass
class GoalEvaluation:
    goal_reached: bool
    need_user_confirmation: bool = False
    reasoning: str = ""
    strategy: str = "heuristic"  # "heuristic" | "llm" | "combined" | "error"
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "goal_reached": self.goal_reached,
            "need_user_confirmation": self.need_user_confirmation,
            "reasoning": self.reasoning,
            "strategy": self.strategy,
            "error": self.error,
        }


# ---------- Heuristic evaluation (only generate.answer) ----------
def _heuristic_eval(state: AgentState) -> GoalEvaluation:
    steps = state.get("history_steps", [])
    last = steps[-1] if steps else {}
    last_name = last.get("name")
    has_answer = bool((state.get("last_answer") or "").strip())

    if last_name == "generate.answer" and has_answer:
        return GoalEvaluation(
            goal_reached=True,
            need_user_confirmation=False,
            reasoning="Final answer produced via generate.answer.",
            strategy="heuristic",
        )

    return GoalEvaluation(
        goal_reached=False,
        need_user_confirmation=True,
        reasoning="Heuristic did not detect completion.",
        strategy="heuristic",
    )


# ---------- LLM evaluation----------
_FUNCTIONS = [{
    "name": "evaluate_goal_status",
    "description": "Return whether the user's goal is reached and if confirmation is needed.",
    "parameters": {
        "type": "object",
        "properties": {
            "goal_reached": {"type": "boolean"},
            "need_user_confirmation": {"type": "boolean"},
            "reasoning": {"type": "string"},
        },
        "required": ["goal_reached"]
    }
}]


class GoalEvaluator:
    def __init__(self, llm_client: Optional[LLMClient] = None):
        self.llm = llm_client or LLMClient()

    def evaluate(self, state: AgentState) -> GoalEvaluation:
        # 1) Check if generate.answer was called
        h = _heuristic_eval(state)
        if h.goal_reached:
            return h

        # 2) Otherwise, delegate to LLM
        messages = [
            {
                "role": "system",
                "content": (
                    "You are an evaluator of progress. Based ONLY on the provided JSON, "
                    "decide if the user's goal is reached. Be conservative; if uncertain, "
                    "say goal_reached=false."
                ),
            },
            {
                "role": "user",
                "content": json.dumps({
                    "intent": state.get("intent"),
                    "last_step": state.get("history_steps", [])[-1] if state.get("history_steps") else None,
                    "slots": state.get("slots", {}),
                    "last_answer": state.get("last_answer"),
                    "intent_confidence": state.get("meta", {}).get("intent_confidence"),
                }, ensure_ascii=False),
            },
        ]

        try:
            resp = self.llm.chat(messages, functions=_FUNCTIONS,
                                 function_call={"name": "evaluate_goal_status"})
            args = json.loads(resp["message"].function_call.arguments)

            return GoalEvaluation(
                goal_reached=bool(args.get("goal_reached", False)),
                need_user_confirmation=bool(args.get("need_user_confirmation", True)),
                reasoning=str(args.get("reasoning", ""))[:400],
                strategy="llm",
            )
        except Exception as e:
            return GoalEvaluation(
                goal_reached=False,
                need_user_confirmation=True,
                reasoning=f"Heuristic failed, LLM error: {e}",
                strategy="error",
                error=str(e),
            )


# Convenience wrapper if you want to call just the heuristic
def heuristic_goal_probe(state: AgentState) -> GoalEvaluation:
    return _heuristic_eval(state)
