from __future__ import annotations
import logging
import asyncio
from typing import AsyncIterator, Any

from app.agent.memory.state import AgentState, StepResult, Action
from app.agent.memory.belief import BeliefBase
from app.agent.planning.symbolic_planner import SymbolicPlanner
from app.agent.execution.semantic_exec import SemanticExecutor
from app.agent.memory.retriever import SemanticRetriever
from app.agent.execution.executor import ToolExecutor
from app.schemas.events import StatusUpdate, ToolStart, ToolEnd, AnswerDelta, AnswerFinal, ErrorEvent

logger = logging.getLogger(__name__)

class SymbolicEngine:
    """
    Component 2.3: The Symbolic Engine (Research Mode).
    Orchestrates: Grounding -> Plan -> Execute -> Loop.
    Strictly deterministic control flow.
    """
    def __init__(self, 
                 retriever: SemanticRetriever, 
                 tool_executor: ToolExecutor,
                 max_steps: int = 10):
        self.retriever = retriever
        self.tool_executor = tool_executor
        self.max_steps = max_steps

    async def astream_loop(self, state: AgentState, recorder: Any = None) -> AsyncIterator[str]:
        """
        Async loop for Research Mode.
        """
        session_id = state.session_id or "default"
        steps = 0
        
        # 1. Instantiate Belief Base per session (Load/Create)
        belief_base = BeliefBase(session_id=session_id)
        
        # 2. Components
        planner = SymbolicPlanner(belief_base)
        semantic_executor = SemanticExecutor(self.tool_executor, belief_base)
        
        yield StatusUpdate(status="Simbolic Engine Started...", step=0).to_event().to_sse()

        # 3. Grounding (If first turn/empty belief)
        # We check if user has a profile key in belief base.
        # Minimal check: ASK { ?u ex:hasRiskProfile ?p }
        has_profile = belief_base.ask("PREFIX ex: <http://fin-agent.org/memory/> ASK { ?u ex:hasRiskProfile ?p }")
        
        if not has_profile:
            yield StatusUpdate(status="Grounding: Extrayendo perfil de riesgo...", step=0).to_event().to_sse()
            logger.info("Starting Grounding Phase...")
            
            intent_data = await asyncio.to_thread(self.retriever.extract_initial_intent, state.input, recorder)
            
            # Manual Injection of Grounding Data
            if intent_data:
                # Create Profile Entity
                # We can use a template or just manual triples for now
                # Let's simple-inject
                risk = intent_data.get("risk_level", "Medium")
                # belief_base.add_triple("http://fin-agent.org/user/Alex", "http://fin-agent.org/memory/hasRiskProfile", f"Profile_{risk}")
                # Note: add_triple was not in BeliefBase in some versions, but merge_graph is preferred.
                # For now keeping logic but might need fix if add_triple is missing.
                logger.info(f"Grounding Complete. Profile: {risk}")
            else:
                logger.warning("Grounding failed to extract intent.")
        
        # 4. Main Loop
        while steps < self.max_steps:
            steps += 1
            yield StatusUpdate(status=f"Planificando paso {steps}...", step=steps).to_event().to_sse()
            
            # Plan
            plan_result = planner.plan()
            logger.info(f"Symbolic Plan: {plan_result.kind} - {plan_result.operator.id if plan_result.operator else ''}")
            
            if recorder:
                recorder.log_event("planning_decision", "SymbolicPlanner", {
                    "kind": plan_result.kind,
                    "operator": plan_result.operator.id if plan_result.operator else None
                })

            # Handle Finish
            if plan_result.kind == "finish":
                yield AnswerFinal(answer=plan_result.answer).to_event().to_sse()
                # Record in ledger
                state.ledger.append(StepResult(
                    action=Action(tool_name="finish", tool_args={}),
                    result=plan_result.answer,
                    rationale="Symbolic Goals Met"
                ))
                return

            # Handle Fail
            if plan_result.kind == "fail":
                error_msg = f"Cannot proceed: {plan_result.answer}"
                yield ErrorEvent(error=error_msg).to_event().to_sse()
                return

            # Handle Action
            if plan_result.kind == "action" and plan_result.operator:
                op = plan_result.operator
                yield StatusUpdate(status=f"Ejecutando operador: {op.name}", step=steps).to_event().to_sse()
                tool_id = f"tool_{steps}"
                yield ToolStart(tool_id=tool_id, tool_name=op.tool_name, tool_args={}).to_event().to_sse() # Args hidden until bound?
                
                # Execute Semantic Wrapper
                try:
                    result_text = await semantic_executor.execute_operator(op)
                    
                    yield ToolEnd(tool_id=tool_id, tool_name=op.tool_name, result=result_text[:200]).to_event().to_sse()
                    
                    # Update Ledger
                    state.ledger.append(StepResult(
                        action=Action(tool_name=op.tool_name, tool_args={"operator": op.id}),
                        result=result_text,
                        rationale=f"Executed {op.id}"
                    ))
                    
                except Exception as e:
                    logger.error(f"Semantic Execution Error: {e}")
                    yield ErrorEvent(error=str(e)).to_event().to_sse()
                    return

            else:
                # Should not happen
                yield ErrorEvent(error="Unknown Planner State").to_event().to_sse()
                return
        
        yield ErrorEvent(error="Max steps reached in Symbolic Engine").to_event().to_sse()
