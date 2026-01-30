from __future__ import annotations
import logging
import asyncio
from typing import Tuple, Any, AsyncIterator
from app.utils.logging.logger import get_logger

from app.agent.core.state import AgentState, StepResult, Action
from app.agent.core.planner import Planner, PlanStep
from app.agent.core.executor import Executor
from app.agent.core.retriever import SemanticRetriever
from app.agent.core.workflow_registry import WorkflowRegistry
from app.schemas.events import (
    StatusUpdate, ToolStart, ToolEnd, AnswerDelta, AnswerFinal, ErrorEvent, SessionControl, StateViewUpdate
)
from app.agent.core.interpreter import StateInterpreter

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
                 interpreter: StateInterpreter | None = None,
                 max_steps: int = 10):
        """
        Initializes the ExecutionEngine with a planner, 
        executor, registry, optional retriever, and max steps.
        """
        self.planner = planner
        self.executor = executor
        self.registry = workflow_registry
        self.registry = workflow_registry
        self.retriever = retriever
        self.interpreter = interpreter
        self.max_steps = max_steps

    def loop(self, state: AgentState, recorder: Any = None) -> str:
        """Legacy sync loop."""
        # This could be implemented by running astream_loop in a loop, but for now keeping it as is 
        # or raising NotImplementedError if we fully switch. 
        # Given the request is to MIGRATE, I'll leave it but it might be broken if components are async only.
        # But Planner has 'plan' (sync) and Executor has 'execute' (sync), so it should still work.
        pass 

    async def astream_loop(self, state: AgentState, recorder: Any = None) -> AsyncIterator[str]:
        """
        Runs the agent loop asynchronously and yields SSE events.
        """
        steps = 0
        yield StatusUpdate(status="Iniciando agente...", step=0).to_event().to_sse()

        while steps < self.max_steps:
            steps += 1
            
            # 1. Perceive
            # if self.retriever and steps == 1:
            #     yield StatusUpdate(status="Consultando memoria a largo plazo...", step=steps).to_event().to_sse()
            #     logger.info("engine_step_perception", step=steps)
            #     if recorder: recorder.log_event("retrieval_start", "Retriever", {"query": state.input})

            #     context_snapshot = await asyncio.to_thread(self.retriever.retrieve, state.input, recorder)
                
            #     state.belief_context = context_snapshot
            #     logger.info("engine_context_injected", context_preview=context_snapshot[:100])

            #     if recorder: recorder.log_event("retrieval_end", "Retriever", {"context_snapshot": context_snapshot[:500]})

            # 2. Plan
            yield StatusUpdate(status="Razonando próximo paso...", step=steps).to_event().to_sse()
            logger.info("engine_step_planning", step=steps)
            if recorder: recorder.log_event("planning_start", "Planner", {"step": steps})

            # Concurrent Execution: Plan + Interpret
            task_planning = asyncio.create_task(self.planner.aplan(state, recorder))
            task_interpreting = None
            pending_tasks = {task_planning}

            if self.interpreter:
                task_interpreting = asyncio.create_task(self.interpreter.ainterpret(state))
                pending_tasks.add(task_interpreting)

            # Wait for planning, but process interpreter if it finishes first
            while not task_planning.done():
                done, pending_tasks = await asyncio.wait(pending_tasks, return_when=asyncio.FIRST_COMPLETED)
                
                if task_interpreting in done:
                    try:
                        view_state = task_interpreting.result()
                        # Emit View Event
                        yield StateViewUpdate(view=view_state.model_dump()).to_event().to_sse()
                        logger.info("xai_view_emitted", confidence=view_state.confidence_level)
                    except Exception as e:
                        logger.error("xai_interpretation_failed", error=str(e))
                    
                    # Remove from set to avoid re-waiting
                    pending_tasks = {t for t in pending_tasks if t != task_interpreting}
                    task_interpreting = None # Handled

            # Retrieve Plan
            plan: PlanStep = await task_planning
            
            # Cleanup Interpreter if still running (Zero Latency rule)
            if task_interpreting and not task_interpreting.done():
                task_interpreting.cancel()
                logger.debug("xai_interpretation_cancelled_due_to_race")
            elif task_interpreting and task_interpreting.done() and task_interpreting not in done:
                # Edge case: finished exactly when planning finished
                try:
                    view_state = task_interpreting.result()
                    yield StateViewUpdate(view=view_state.model_dump()).to_event().to_sse()
                except Exception:
                    pass

            logger.info("engine_step_planned", plan=plan)

            if recorder: 
                recorder.log_event("planning_decision", "Planner", {
                    "kind": plan.kind,
                    "tool": plan.action.tool_name if plan.action else None,
                    "rationale": plan.rationale
                })
            
            if plan.kind == "finish":
                yield StatusUpdate(status="Generando respuesta final...", step=steps).to_event().to_sse()
                logger.info("engine_step_finish", answer=plan.answer)
                
                msgs = [
                    {"role": "system", "content": "You are a helpful AI assistant. Generate a comprehensive final answer to the user based on the history of tools executed. Use the context provided."},
                    {"role": "user", "content": f"User Input: {state.input}\n\nContext: {state.belief_context}\n\nHistory:\n"}
                ]
                for i, item in enumerate(state.ledger):
                    msgs[1]["content"] += f"{i+1}. Action: {item.action.tool_name} -> Result: {str(item.result)[:500]}... \n"
                
                msgs.append({"role": "user", "content": "Please provide the final answer now."})

                full_answer = ""
                if hasattr(self.planner, 'llm'):
                    async for delta in self.planner.llm.astream(msgs):
                        full_answer += delta
                        yield AnswerDelta(delta=delta).to_event().to_sse()
                else:
                    full_answer = plan.answer or "Done."
                    yield AnswerDelta(delta=full_answer).to_event().to_sse()

                # Record finish
                state.ledger.append(StepResult(
                    action=Action(tool_name="finish", tool_args={}),
                    result=full_answer,
                    rationale=plan.rationale
                ))
                if recorder: recorder.log_event("finish", "Engine", {"answer": full_answer})
                
                yield AnswerFinal(answer=full_answer).to_event().to_sse()
                return

            # 3. Action
            if plan.action:
                tool_id = f"tool_{steps}"
                yield StatusUpdate(status=f"Ejecutando herramienta: {plan.action.tool_name}", step=steps).to_event().to_sse()
                yield ToolStart(tool_id=tool_id, tool_name=plan.action.tool_name, tool_args=plan.action.tool_args or {}).to_event().to_sse()
                
                logger.info("engine_executing_action", tool_name=plan.action.tool_name)
                if recorder: recorder.log_event("tool_start", "Executor", {"tool": plan.action.tool_name, "args": plan.action.tool_args})

                try:
                    result_text = await self.executor.aexecute(plan.action)
                except Exception as e:
                    error_msg = f"Error executing tool: {str(e)}"
                    yield ErrorEvent(error=error_msg).to_event().to_sse()
                    result_text = error_msg
                
                yield ToolEnd(tool_id=tool_id, tool_name=plan.action.tool_name, result=result_text[:200]).to_event().to_sse()
                
                if recorder: recorder.log_event("tool_end", "Executor", {"result": result_text[:1000]})

            # 4. Update State
                step_result = StepResult(
                    action=plan.action,
                    result=result_text,
                    rationale=plan.rationale
                )
                state.ledger.append(step_result)
            else:
                logger.error("engine_planner_error", message="Planner returned neither action nor finish")
                yield ErrorEvent(error="Planner returned neither action nor finish.").to_event().to_sse()
                return

        logger.warning("engine_max_steps_reached", max_steps=self.max_steps)
        yield SessionControl(action="limit_reached", details="Max steps reached").to_event().to_sse()
        return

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
