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
                 workflow_registry: WorkflowRegistry,
                 retriever: SemanticRetriever | None = None, 
                 max_steps: int = 10):
        """
        Initializes the ExecutionEngine with a planner, 
        executor, registry, optional retriever, and max steps.
        """
        self.planner = planner
        self.executor = executor
        self.registry = workflow_registry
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
                Executes a deterministic workflow sequence.
                Data Piping relies on index-based access to the state ledger (e.g., {step_0}).
                """
                workflow = self.registry.get_workflow(workflow_id)
                if not workflow:
                    raise ValueError(f"Workflow '{workflow_id}' not found.")

                # Watermark: Where does THIS workflow run start in the global history?
                start_idx = len(state.ledger)
                
                logger.info("workflow_start", id=workflow_id)
                if recorder: recorder.log_event("workflow_start", "Engine", {"id": workflow_id, "params": params})

                try:
                    for i, step_template in enumerate(workflow.steps):
                        
                        # --- PHASE 1: CONTEXT BUILDING ---
                        # Combine User Params + History of CURRENT run (sliced by start_idx)
                        context = params.copy()
                        for idx, step in enumerate(state.ledger[start_idx:]):
                            context[f"step_{idx}"] = step.result

                        # --- PHASE 2: RESOLUTION ---
                        # Inject values into placeholders (e.g., "{symbol}", "{step_0}")
                        action = step_template.resolve(context)
                        
                        # Log the resolution detail so we see what arguments were actually generated
                        if recorder:
                            recorder.log_event("workflow_step_resolve", "Engine", {
                                "step_index": i, 
                                "resolved_action": action.model_dump()
                            })

                        # --- PHASE 3: EXECUTION & PERSISTENCE ---
                        # Use 'tool_start' to match the loop's trace schema
                        if recorder: 
                            recorder.log_event("tool_start", "Executor", {
                                "tool": action.tool_name, 
                                "args": action.tool_args,
                                "workflow_step": i
                            })

                        result = self.executor.execute(action)
                        
                        # Use 'tool_end' to match the loop's trace schema
                        if recorder:
                            recorder.log_event("tool_end", "Executor", {
                                "result": result[:1000],
                                "workflow_step": i
                            })
                        
                        state.ledger.append(StepResult(
                            action=action,
                            result=result,
                            rationale=f"Workflow '{workflow_id}' Step {i}"
                        ))

                        if recorder: 
                            recorder.log_event("step_complete", "Engine", {"step": i, "tool": action.tool_name})

                    # Return the result of the last executed step
                    final_res = state.ledger[-1].result if len(state.ledger) > start_idx else ""
                    
                    if recorder: recorder.log_event("workflow_end", "Engine", {"status": "success", "final_result_preview": final_res[:100]})
                    return final_res

                except Exception as e:
                    logger.error("workflow_failed", error=str(e))
                    if recorder: recorder.log_event("workflow_error", "Engine", {"error": str(e)})
                    raise e
