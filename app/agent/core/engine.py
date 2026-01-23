from __future__ import annotations
import logging
from typing import Tuple, Any
from app.utils.logging.logger import get_logger

from app.agent.core.state import AgentState, StepResult, Action
from app.agent.core.planner import Planner, PlanStep
from app.agent.core.executor import Executor
from app.agent.core.retriever import SemanticRetriever
from app.agent.core.workflow_registry import WorkflowRegistry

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

    def loop(self, state: AgentState, recorder: Any = None) -> str:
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
                if recorder: recorder.log_event("retrieval_start", "Retriever", {"query": state.input})

                context_snapshot = self.retriever.retrieve(state.input, recorder)
                state.belief_context = context_snapshot
                logger.info("engine_context_injected", context_preview=context_snapshot[:100])

                if recorder: recorder.log_event("retrieval_end", "Retriever", {"context_snapshot": context_snapshot[:500]})

            # 2. Plan
            logger.info("engine_step_planning", step=steps)
            if recorder: recorder.log_event("planning_start", "Planner", {"step": steps})

            plan: PlanStep = self.planner.plan(state, recorder)
            logger.info("engine_step_planned", plan=plan)

            if recorder: 
                recorder.log_event("planning_decision", "Planner", {
                    "kind": plan.kind,
                    "tool": plan.action.tool_name if plan.action else None,
                    "rationale": plan.rationale
                })
            
            if plan.kind == "finish":
                logger.info("engine_step_finish", answer=plan.answer)
                # Record this "Finish" decision in the ledger
                state.ledger.append(StepResult(
                    action=Action(tool_name="finish", tool_args={}),
                    result=plan.answer or "Done.",
                    rationale=plan.rationale
                ))
                if recorder: recorder.log_event("finish", "Engine", {"answer": plan.answer})
                return plan.answer or "Done."

            # 2. Action
            if plan.action:
                logger.info("engine_executing_action", tool_name=plan.action.tool_name)
                if recorder: recorder.log_event("tool_start", "Executor", {"tool": plan.action.tool_name, "args": plan.action.tool_args})

                result_text = self.executor.execute(plan.action)
                
                if recorder: recorder.log_event("tool_end", "Executor", {"result": result_text[:1000]})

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

    def run_workflow(self, workflow_id: str, params: dict, state: AgentState, recorder: Any = None) -> str:
        """
        Executes a deterministic workflow by ID.
        """
        registry = WorkflowRegistry() # In a real app, this should be injected
        workflow = registry.get_workflow(workflow_id)
        
        if not workflow:
            error_msg = f"Workflow '{workflow_id}' not found."
            logger.error(error_msg)
            if recorder: recorder.log_event("error", "Engine", {"error": error_msg})
            return error_msg

        logger.info("engine_workflow_start", workflow_id=workflow_id)
        if recorder: recorder.log_event("workflow_start", "Engine", {"workflow_id": workflow_id})

        last_result = ""
        
        try:
            for i, step_template in enumerate(workflow.steps):
                # 1. Resolve Action
                action = step_template.resolve(params)
                
                logger.info("engine_workflow_step_start", step_index=i, tool=action.tool_name)
                if recorder: 
                    recorder.log_event("step_start", "Engine", {
                        "step_index": i, 
                        "tool": action.tool_name,
                        "args": action.tool_args
                    })

                # 2. Execute
                result_text = self.executor.execute(action)
                last_result = result_text

                # 3. Record to Ledger
                step_result = StepResult(
                    action=action,
                    result=result_text,
                    rationale=f"Workflow Step {i+1}: {step_template.tool_name}"
                )
                state.ledger.append(step_result)

                if recorder:
                    recorder.log_event("step_end", "Engine", {
                        "step_index": i,
                        "result": result_text[:500]
                    })
            
            if recorder: recorder.log_event("workflow_end", "Engine", {"status": "success"})
            return last_result

        except Exception as e:
            logger.error("engine_workflow_error", error=str(e))
            if recorder: recorder.log_event("workflow_error", "Engine", {"error": str(e)})
            raise e
