from __future__ import annotations
import logging
from typing import Tuple
from app.utils.logging.logger import get_logger

from app.agent.core.state import AgentState, StepResult, Action
from app.agent.core.planner import Planner, PlanStep
from app.agent.core.executor import Executor
from app.agent.core.retriever import SemanticRetriever

from app.agent.core.executor import Executor

logger = get_logger(__name__)

class ExecutionEngine:
    """
    The ExecutionEngine orchestrates the agent's reasoning loop.
    It follows the Perceive -> Plan -> Execute cycle.
    """
    def __init__(self, 
                 planner: Planner, 
                 executor: Executor, 
                 retriever: SemanticRetriever | None = None, 
                 max_steps: int = 10):
        """
        Initializes the ExecutionEngine with a planner, 
        executor, optional retriever, and max steps.
        """
        self.planner = planner
        self.executor = executor
        self.retriever = retriever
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
            
            # 1. Perceive
            if self.retriever and steps == 1:
                # Semantic retrieval based on input
                logger.info("engine_step_perception", step=steps)
                context_snapshot = self.retriever.retrieve(state.input)
                state.belief_context = context_snapshot
                logger.info("engine_context_injected", context_preview=context_snapshot[:100])

            # 2. Plan
            logger.info("engine_step_planning", step=steps)
            plan: PlanStep = self.planner.plan(state)
            logger.info("engine_step_planned", plan=plan)
            
            if plan.kind == "finish":
                logger.info("engine_step_finish", answer=plan.answer)
                # Record this "Finish" decision in the ledger
                state.ledger.append(StepResult(
                    action=Action(tool_name="finish", tool_args={}),
                    result=plan.answer or "Done.",
                    rationale=plan.rationale
                ))
                return plan.answer or "Done."

            # 2. Action
            if plan.action:
                logger.info("engine_executing_action", tool_name=plan.action.tool_name)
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
                logger.error("engine_planner_error", message="Planner returned neither action nor finish")
                return "Error: Planner returned neither action nor finish."

        logger.warning("engine_max_steps_reached", max_steps=self.max_steps)
        return "Max steps reached without a final answer."
