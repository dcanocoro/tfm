from __future__ import annotations
from typing import Callable, Optional, Dict, Any, List
import time

from app.agent.agent_state import AgentState
from app.utils.logging.logger import get_logger
from app.agent.goal_evaluator import GoalEvaluator
from app.agent.errors import PlanningError, ExecutionError
from app.agent.plan.planner import Planner

logger = get_logger(__name__)

class AgentController:
    """
    Decision+execution loop with hybrid goal evaluation.

    Auto-stops when:
      * evaluation.goal_reached is True
      * doesn't require human confirmation (or auto_accept_completion=True)
    """
    def __init__(
        self,
        planner: Planner,
        executor,  # must accept: run_step(state, plan_dict)
        goal_evaluator: Optional[GoalEvaluator] = None,
        max_steps: int = 1,
        auto_accept_completion: bool = False,
        post_step_hooks: Optional[List[Callable[[AgentState, AgentState, Dict[str, Any]], None]]] = None,
        enable_heuristic_probe: bool = True,
    ):
        self.planner = planner
        self.executor = executor
        self.goal_evaluator = goal_evaluator or GoalEvaluator()
        self.max_steps = max_steps
        self.auto_accept_completion = auto_accept_completion
        self.post_step_hooks = post_step_hooks or []
        self.enable_heuristic_probe = enable_heuristic_probe


    def run(self, state: AgentState) -> AgentState:
        start = time.time()
        intent_name = state.get("derived", {}).get("intent", {}).get("name")
        logger.info("agent_controller_start", intent=intent_name)

        # If a previous run already marked goal reached & needs confirmation, stop early
        goal_status = state.get("derived", {}).get("goal_status", {}) or {}
        if goal_status.get("reached") and goal_status.get("need_confirmation") and not self.auto_accept_completion:
            logger.info("finish_pending_confirmation")
            self._record_controller_time(state, start)
            logger.info("agent_controller_end", elapsed_s=self._get_controller_time(state))
            return state
        
        # Begin a run
        profile = "MAJOR" if self.max_steps > 1 else "MINOR"
        run_id = state.begin_run(profile=profile,
                                reason=f"controller(max_steps={self.max_steps})",
                                budget={"run_tokens": 0})  # keep it simple

        try:
            for _ in range(self.max_steps):

                # 1. Retrieve state
                prev_state = AgentState(**state.snapshot())

                # 2. Plan
                plan = self._plan_next_step(state)
                if "sequence" in plan:
                    step_name = f"sequence[{len(plan.get('sequence') or [])}]"
                else:
                    step_name = plan.get("action") or plan.get("next_step") or (
                        f"{plan.get('verb')}.{plan.get('object')}" if plan.get('verb') and plan.get('object') else "unknown"
                    )
                logger.info("planned_step", step=step_name,
                            source=plan.get("planner_source"),
                            confidence=plan.get("plan_confidence"))

                # 3. Execute
                try:
                    exec_result = self.executor.run_step(state, plan)
                except Exception as e:
                    raise ExecutionError(f"Error executing {step_name}: {e}") from e

                step_info = {"plan": plan, "result": exec_result, "step_name": step_name}
                for hook in self.post_step_hooks:
                    try:
                        hook(prev_state, state, step_info)
                    except Exception as hook_err:
                        logger.warning("post_step_hook_failed", error=str(hook_err))

                # 4. Goal evaluation → persist to derived.goal_status
                evaluation = self.goal_evaluator.evaluate(state)
                try:
                    state.set_goal_status(
                        reached=evaluation.goal_reached,
                        need_confirmation=getattr(evaluation, "need_user_confirmation", False),
                        reasoning=getattr(evaluation, "reasoning", ""),
                        strategy=getattr(evaluation, "strategy", "heuristic"),
                    )
                except Exception:
                    pass
                
                # 5. Check stop conditions
                if evaluation.goal_reached:
                    logger.info("goal_suggested",
                                strategy=getattr(evaluation, "strategy", "heuristic"),
                                need_user_confirmation=getattr(evaluation, "need_user_confirmation", False))
                    if self.auto_accept_completion and not getattr(evaluation, "need_user_confirmation", False):
                        logger.info("goal_auto_accepted")
                    break

       # 6. Close the run         
        finally:
            state.end_run()

        # 7. record controller timing and return state
        elapsed = round(time.time() - start, 3)
        state.get("ledger", {}).get("runs", [])[-1]["controller_time_s"] = elapsed
        logger.info("agent_controller_end", elapsed_s=elapsed)
        return state


    # ---------------- Internals -----------------
    def _plan_next_step(self, state: AgentState) -> Dict[str, Any]:
        plan = self.planner.plan_next_step(state)
        if not plan:
            raise PlanningError("Planner returned empty plan")

        # Accept unified "action" or "sequence"
        if "sequence" in plan:
            return plan

        if "action" in plan and isinstance(plan.get("action"), str):
            # Also maintain backwards-compatible fields for observability/UI
            try:
                v, o = plan["action"].split(".", 1)
                plan.setdefault("verb", v)
                plan.setdefault("object", o)
                plan.setdefault("next_step", plan["action"])
            except ValueError:
                raise PlanningError("Invalid action format; expected 'verb.object'")
            return plan

        # Legacy fallback: require verb/object, synthesize action/next_step
        if "verb" in plan and "object" in plan:
            plan.setdefault("next_step", f"{plan['verb']}.{plan['object']}")
            plan.setdefault("action", plan["next_step"])
            return plan

        raise PlanningError("Planner did not return an action or verb/object")

    def _record_controller_time(self, state: AgentState, start: float) -> None:
        elapsed = round(time.time() - start, 3)
        runs = state.get("ledger", {}).get("runs", [])
        if runs:
            # Attach measurement to the active run record
            runs[-1]["controller_time_s"] = elapsed
        else:
            # Fallback: place under volatile metrics (ephemeral by design)
            state.setdefault("volatile", {}).setdefault("metrics", {})["controller_time_s"] = elapsed

    def _get_controller_time(self, state: AgentState) -> float:
        runs = state.get("ledger", {}).get("runs", [])
        if runs and "controller_time_s" in runs[-1]:
            return runs[-1]["controller_time_s"]
        return state.get("volatile", {}).get("metrics", {}).get("controller_time_s", 0.0)
