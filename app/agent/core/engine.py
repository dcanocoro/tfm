from __future__ import annotations
import logging
from typing import Tuple

from app.agent.core.state import AgentState, StepResult, Action
from app.agent.core.planner import Planner, PlanStep
from app.agent.core.executor import Executor

logger = logging.getLogger("agent.core.engine")

class ExecutionEngine:
    def __init__(self, planner: Planner, executor: Executor, max_steps: int = 10):
        self.planner = planner
        self.executor = executor
        self.max_steps = max_steps

    def loop(self, state: AgentState) -> str:
        """
        Runs the agent loop.
        Mutates 'state' in place by appending to the ledger.
        Returns the final answer string.
        """
        steps = 0
        while steps < self.max_steps:
            steps += 1
            
            # 1. Plan
            logger.info(f"Step {steps}: Planning...")
            plan: PlanStep = self.planner.plan(state)
            
            if plan.kind == "finish":
                logger.info("Plan decided to finish.")
                # We could optionally record this "Finish" decision in the ledger too context
                # But requirement says "If Action -> Append ... Repeat. If Finish -> Return."
                # So we stop.
                return plan.answer or "Done."

            # 2. Action
            if plan.action:
                logger.info(f"Executing action: {plan.action.tool_name}")
                result_text = self.executor.execute(plan.action)
                
                # 3. Update State
                step_result = StepResult(
                    action=plan.action,
                    result=result_text,
                    rationale=plan.rationale
                )
                state.ledger.append(step_result)
            else:
                # Should not happen if type system works and planner follows protocol
                return "Error: Planner returned neither action nor finish."

        return "Max steps reached without a final answer."
