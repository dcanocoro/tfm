from __future__ import annotations
from typing import Callable, Optional, Dict, Any, List
import time

from app.services.agents.agent_state import AgentState
from app.utils.logging.logger import get_logger
from app.services.agents.goal_evaluator import GoalEvaluator, GoalEvaluation, heuristic_goal_probe

logger = get_logger(__name__)


class AgentController:
    """Loop de decisión + ejecución con evaluación híbrida del objetivo.

    Parada automática sólo si:
      * evaluation.goal_reached == True
      * NO requiere confirmación humana
      * auto_accept_completion == True
    En todos los casos, si evaluation.goal_reached=True se marca meta.propose_finish=True
    para que la capa superior (endpoint/UI) pueda pedir confirmación.
    """
    def __init__(
        self,
        planner,
        executor,
        goal_evaluator: Optional[GoalEvaluator] = None,
        max_steps: int = 1,
        auto_accept_completion: bool = False,
        post_step_hooks: Optional[List[Callable[[AgentState, AgentState, Dict[str, Any]], None]]] = None,
        enable_heuristic_probe: bool = True,
    ):
        self.planner = planner
        self.executor = executor
        self.goal_evaluator = goal_evaluator
        self.max_steps = max_steps
        self.auto_accept_completion = auto_accept_completion
        self.post_step_hooks = post_step_hooks or []
        self.enable_heuristic_probe = enable_heuristic_probe

    def run(self, state: AgentState) -> AgentState:
        start = time.time()
        logger.info("agent_controller_start", intent=state.get("intent"))
        state.setdefault("meta", {})

        for i in range(self.max_steps):
            # 1. Verificación previa: si ya se propuso finalización y no auto-aceptamos, no ejecutamos más
            if state.get("meta", {}).get("propose_finish") and not self.auto_accept_completion:
                logger.info("finish_pending_confirmation")
                break

            # 2. Planificación
            prev_state = AgentState(**state.snapshot())
            plan = self._plan_next_step(state)
            step_name = plan["next_step"]
            logger.info("planned_step", step=step_name, source=plan.get("planner_source"))

            # 3. Ejecución
            try:
                exec_result = self.executor.run_step(state, step_name)
            except Exception as e:
                raise ExecutionError(f"Error ejecutando {step_name}: {e}") from e

            # 4. Registrar paso (enriquecido)
            state.setdefault("history_steps", [])
            step_info = {
                "name": step_name,
                "ts": time.time(),
                "planner_source": plan.get("planner_source"),
                "planner_confidence": plan.get("plan_confidence"),
                "rationale": plan.get("rationale"),
                "result": exec_result,
            }
            if exec_result.get("type") == "step" and state["history_steps"] and state["history_steps"][-1].get("name") == step_name:
                state["history_steps"][-1].update(step_info)
            else:
                state["history_steps"].append(step_info)

            # 5. Hooks (reward, métricas, etc.)
            for hook in self.post_step_hooks:
                hook(prev_state, state, step_info)

            # 6. Evaluación híbrida del objetivo
            evaluation = self._hybrid_goal_evaluation(state)
            state["meta"]["last_goal_evaluation"] = evaluation.to_dict()

            if evaluation.goal_reached:
                # Marcar propuesta de finalización (si no estaba)
                state["meta"]["propose_finish"] = True
                logger.info("goal_suggested", strategy=evaluation.strategy, need_user_confirmation=evaluation.need_user_confirmation)
                if self.auto_accept_completion and not evaluation.need_user_confirmation:
                    logger.info("goal_auto_accepted")
                    break
                # Si requiere confirmación humana, se detiene la ejecución adicional
                break

        state["meta"]["controller_time_s"] = round(time.time() - start, 3)
        logger.info("agent_controller_end", elapsed_s=state["meta"]["controller_time_s"])
        return state

    # ---------------- Internos -----------------
    def _plan_next_step(self, state: AgentState) -> Dict[str, Any]:
        plan = self.planner.plan_next_step(state)
        if not plan or "next_step" not in plan:
            raise PlanningError("Planner no devolvió 'next_step'")
        return plan

    def _hybrid_goal_evaluation(self, state: AgentState) -> GoalEvaluation:
        # Heurística suave primero (barata)
        heuristic_eval = heuristic_goal_probe(state) if self.enable_heuristic_probe else GoalEvaluation(False)

        # Si heurística no sugiere meta, quizá no llamamos al LLM para ahorrar
        if not heuristic_eval.goal_reached and self.goal_evaluator is None:
            return heuristic_eval

        if self.goal_evaluator is None:
            return heuristic_eval

        # LLM evalúa (puede sobre-escribir reasoning)
        llm_eval = self.goal_evaluator.evaluate(state)

        # Combinación: si cualquiera marca goal_reached -> goal_reached True
        if heuristic_eval.goal_reached or llm_eval.goal_reached:
            # Necesidad de confirmación: True si cualquiera de los dos la requiere
            need_confirm = (heuristic_eval.need_user_confirmation if heuristic_eval.goal_reached else False) \
                or (llm_eval.need_user_confirmation if llm_eval.goal_reached else False)
            reasoning = " | ".join(filter(None, [heuristic_eval.reasoning, llm_eval.reasoning]))
            return GoalEvaluation(True, reasoning=reasoning, need_user_confirmation=need_confirm, strategy="combined")

        # Ninguno alcanzó
        reasoning = " | ".join(filter(None, [heuristic_eval.reasoning, llm_eval.reasoning]))
        return GoalEvaluation(False, reasoning=reasoning, need_user_confirmation=True, strategy="combined")
