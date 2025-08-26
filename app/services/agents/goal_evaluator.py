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


# ---------- Heuristic evaluation (generate.answer produced a fresh answer) ----------
def _heuristic_eval(state: AgentState) -> GoalEvaluation:
    # Last executed step (from run ledger)
    runs = state.get("ledger", {}).get("runs", [])
    last_step = runs[-1].get("steps", [])[-1] if (runs and runs[-1].get("steps")) else None
    last_name = (last_step or {}).get("name")

    # Last answer artifact (from derived)
    answer_info = state.get("derived", {}).get("answer", {}) or {}
    has_answer_text = bool((answer_info.get("text") or "").strip())
    fresh_answer = has_answer_text and (not state.is_stale("answer"))

    if last_name == "generate.answer" and fresh_answer:
        return GoalEvaluation(
            goal_reached=True,
            need_user_confirmation=False,
            reasoning="Final answer produced via generate.answer and is fresh w.r.t. inputs.",
            strategy="heuristic",
        )

    return GoalEvaluation(
        goal_reached=False,
        need_user_confirmation=True,
        reasoning="Heuristic did not detect completion.",
        strategy="heuristic",
    )


# ---------- LLM evaluation ----------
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
        # 1) Cheap heuristic first
        h = _heuristic_eval(state)
        if h.goal_reached:
            return h

        # 2) Otherwise, delegate to LLM with the correct state slices
        runs = state.get("ledger", {}).get("runs", [])
        last_step = runs[-1].get("steps", [])[-1] if (runs and runs[-1].get("steps")) else None

        intent_info = state.get("derived", {}).get("intent", {}) or {}
        intent_name = intent_info.get("name")
        intent_conf = intent_info.get("confidence")

        slots = state.get("inputs", {}).get("slots", {}) or {}

        answer_info = state.get("derived", {}).get("answer", {}) or {}
        last_answer = answer_info.get("text")
        answer_based_on_rev = answer_info.get("based_on_rev")
        stale_answer = state.is_stale("answer")

        payload = {
            "intent": intent_name,
            "intent_confidence": intent_conf,
            "slots": slots,
            "last_step": last_step,
            "last_answer": last_answer,
            "answer_based_on_rev": answer_based_on_rev,
            "stale_answer": stale_answer,
            "rev": state.get("rev"),
        }

        messages = [
            {
                "role": "system",
                "content": (
                    "You are an evaluator of progress. Based ONLY on the provided JSON, "
                    "decide if the user's goal is reached. Be conservative; if uncertain, "
                    "say goal_reached=false."
                ),
            },
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ]

        try:
            resp = self.llm.chat(
                messages,
                functions=_FUNCTIONS,
                function_call={"name": "evaluate_goal_status"},
            )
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
