from __future__ import annotations
from dataclasses import dataclass
from typing import Optional, Dict, Any
import json

from app.services.agents.agent_state import AgentState
from app.utils.logging.logger import get_logger
from app.services.agents.llm_client.llm_client import LLMClient

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Dataclass para la evaluación del objetivo
# ---------------------------------------------------------------------------
@dataclass
class GoalEvaluation:
    goal_reached: bool
    reasoning: str = ""
    need_user_confirmation: bool = True
    strategy: str = "heuristic"  # heuristic | llm | combined | error
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "goal_reached": self.goal_reached,
            "reasoning": self.reasoning,
            "need_user_confirmation": self.need_user_confirmation,
            "strategy": self.strategy,
            "error": self.error,
        }

# ---------------------------------------------------------------------------
# Excepciones simples
# ---------------------------------------------------------------------------
class PlanningError(RuntimeError):
    pass
class ExecutionError(RuntimeError):
    pass
class GoalNotReached(RuntimeError):
    pass


class GoalEvaluator:
    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    def evaluate(self, state: AgentState) -> GoalEvaluation:
        """Evalúa vía LLM si se alcanzó el objetivo y devuelve un objeto GoalEvaluation."""
        messages = [
            {
                "role": "system",
                "content": (
                    "Eres un evaluador del progreso de un asistente inteligente. "
                    "Determina si el objetivo del usuario se ha alcanzado, basado en el intent, "
                    "el estado actual y la última acción ejecutada."
                )
            },
            {
                "role": "user",
                "content": json.dumps({
                    "intent": state.get("intent"),
                    "last_action": state["history_steps"][-1] if state["history_steps"] else None,
                    "working_memory": state.get("working_memory", {}),
                    "meta": state.get("meta", {}),
                    "slots": state.get("slots", {}),
                    "last_answer": state.get("last_answer", None),
                }, ensure_ascii=False)
            }
        ]

        functions = [{
            "name": "evaluate_goal_status",
            "description": "Indica si se ha alcanzado el objetivo.",
            "parameters": {
                "type": "object",
                "properties": {
                    "goal_reached": {"type": "boolean"},
                    "reasoning": {"type": "string"},
                    "need_user_confirmation": {"type": "boolean"},
                },
                "required": ["goal_reached"]
            }
        }]

        try:
            response = self.llm.chat(messages, functions=functions, function_call={"name": "evaluate_goal_status"})
            args = json.loads(response["message"].function_call.arguments)

            state["meta"]["goal_evaluation"] = {
                "llm_result": args,
                "latency": response["latency"],
            }

            return GoalEvaluation(
                goal_reached=args.get("goal_reached", False),
                reasoning=args.get("reasoning", ""),
                need_user_confirmation=args.get("need_user_confirmation", True),
                strategy="llm",
            )

        except Exception as e:
            state["meta"]["goal_evaluation"] = {"error": str(e)}
            return GoalEvaluation(False, strategy="error", error=str(e))

    def __call__(self, state: AgentState) -> bool:
        evaluation = self.evaluate(state)
        return evaluation.goal_reached and not evaluation.need_user_confirmation


def heuristic_goal_probe(state: AgentState) -> GoalEvaluation:
    intent = state.get("intent")
    executed = {s["name"] for s in state.get("history_steps", [])}
    if intent == "compare_stocks":
        # Señal suave: se ejecutó llm_explain -> sugerir finalización (requiere confirmación humana)
        if "llm_explain" in executed and state.get("last_answer"):
            return GoalEvaluation(True, reasoning="Se generó explicación final (llm_explain).", need_user_confirmation=True, strategy="heuristic")
    # Por defecto no finaliza
    return GoalEvaluation(False, reasoning="Condiciones heurísticas no cumplidas", strategy="heuristic")
