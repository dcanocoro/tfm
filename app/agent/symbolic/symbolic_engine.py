from __future__ import annotations
import logging
import asyncio
from typing import AsyncIterator, Any
from rdflib import Graph, Literal, RDF
from app.agent.symbolic.namespaces import FIN, EX, USER

from app.agent.common.memory.state import AgentState, StepResult, Action
from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.symbolic_planner import SymbolicPlanner
from app.agent.symbolic.semantic_exec import SemanticExecutor
from app.agent.symbolic.semantic_extractor import SemanticExtractor
from app.agent.common.memory.retriever import SemanticRetriever
from app.agent.common.executor import ToolExecutor
from app.agent.symbolic.workbench import WorkbenchAPI, WorkbenchSnapshotBuilder
from app.tools.neural.context import ToolContext
from app.schemas.events import StatusUpdate, ToolStart, ToolEnd, AnswerDelta, AnswerFinal, ErrorEvent

logger = logging.getLogger(__name__)

# Try to import LLMClient for extraction support (graceful degradation)
try:
    from app.llm_client.llm_client import LLMClient
    _HAS_LLM_CLIENT = True
except ImportError:
    _HAS_LLM_CLIENT = False
    logger.warning("LLMClient not available — SemanticExtractor will be disabled.")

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
        # Keep all symbolic components on the same session-scoped BeliefBase.
        # Without this, tools can read a stale/default graph via singleton context.
        if getattr(self.tool_executor, "ctx", None) is not None:
            self.tool_executor.ctx = ToolContext(
                belief_base=belief_base,
                llm_client=self.tool_executor.ctx.llm_client,
            )
        if hasattr(self.retriever, "belief_base"):
            self.retriever.belief_base = belief_base
        belief_base.update("PREFIX ex: <http://fin-agent.org/memory/> DELETE WHERE { ?s ex:latestThesisRun ?o }", target="world")
        
        # [FIX] Persist lastUserMessage to ensure OP1 feasibility
        # Ideally this comes from the State, but we must write it to the Graph so SPARQL can see it.
        if state.input:
             # Sanitize input for SPARQL string injection (basic) or use parameterized update if available (v0 not yet)
             safe_input = state.input.replace('"', '\\"').replace('\n', ' ')
             belief_base.update(f"""
                 PREFIX ex: <http://fin-agent.org/memory/>
                 DELETE {{ ?s ex:lastUserMessage ?msg }} WHERE {{ ?s a ex:Session ; ex:lastUserMessage ?msg }} ;
                 INSERT {{ ?s ex:lastUserMessage "{safe_input}" }} WHERE {{ ?s a ex:Session }}
             """, target="world")

        # 2. Components
        planner = SymbolicPlanner(belief_base)

        # Create SemanticExtractor (if LLMClient available)
        extractor = None
        if _HAS_LLM_CLIENT:
            try:
                llm = LLMClient(provider="openai", model="gpt-4o-mini", temperature=0)
                extractor = SemanticExtractor(llm_client=llm)
            except Exception as exc:
                logger.warning("Could not create SemanticExtractor: %s", exc)

        semantic_executor = SemanticExecutor(self.tool_executor, belief_base, extractor=extractor)

        # Workbench Integration (Phase 1)
        wb_api = WorkbenchAPI(belief_base)
        wb_builder = WorkbenchSnapshotBuilder(belief_base)
        
        # Ensure Deliberative Context exists
        wb_api.ensure_context()
        
        yield StatusUpdate(status="Simbolic Engine Started...", step=0).to_event().to_sse()

        # 3. Grounding (If first turn/empty belief)
        # We check if user has a profile key in belief base.
        # [FIX] Use ex:hasProfile to align with OP2 precondition and Grounding logic
        has_profile = belief_base.ask("PREFIX ex: <http://fin-agent.org/memory/> ASK { ?u ex:hasProfile ?p }")
        
        if not has_profile:
            yield StatusUpdate(status="Grounding: Extrayendo perfil de riesgo...", step=0).to_event().to_sse()
            logger.info("Starting Grounding Phase...")
            

            intent_data = await asyncio.to_thread(self.retriever.extract_initial_intent, state.input, recorder)

            if intent_data:
                # Store intent in Workbench
                wb_api.set_conversation_intent(intent_data)
                
                # Activate Base Goal
                wb_api.activate_goal(goal_type="IntencionClara", priority=1.0)

                # Store intent explicitly in state for frontend/debug (optional, as it is in snapshot too)
                state.intent = intent_data

                g = Graph()
                g.bind("ex", EX)
                g.bind("fin", FIN)
                g.bind("user", USER)

                session_uri = belief_base.get_session_uri()

                run_id = "grounding"  # o uuid corto
                pr = EX[f"ProfileRun_{run_id}"]
                prof = EX[f"InvestorProfile_{run_id}"]

                g.add((pr, RDF.type, EX.ProfileRun))
                # [FIX]: Use FIN.InvestorProfile (Schema) instead of EX.InvestorProfile (Data)
                g.add((prof, RDF.type, FIN.InvestorProfile))
                
                g.add((session_uri, EX.latestProfileRun, pr))
                g.add((pr, EX.producedProfile, prof))
                
                # [FIX]: Link Session -> Profile directly (Satisfy OP 2 Precondition)
                g.add((session_uri, EX.hasProfile, prof)) 

                risk = intent_data.get("risk_level")
                if risk:
                    # [FIX] Use consistent namespace if possible
                    g.add((prof, FIN.riskLevel, Literal(risk)))

                # sectors array → preferredSector multi-valued
                for s in intent_data.get("sectors", []) or []:
                    g.add((prof, EX.preferredSector, Literal(s)))

                belief_base.merge_graph(g)
                logger.info("Grounding Complete (merged profile graph).")
        
        # Update Snapshot after Grounding
        try:
            snapshot = wb_builder.build()
            state.workbench_snapshot = snapshot.model_dump()
        except Exception as e:
            logger.error(f"Failed to build initial workbench snapshot: {e}")

        # 4. Main Loop
        while steps < self.max_steps:
            steps += 1
            yield StatusUpdate(status=f"Planificando paso {steps}...", step=steps).to_event().to_sse()
            

            # Plan
            # [FIX] Pass snapshot to planner (even if unused in MVP, it's in the contract)
            plan_result = planner.plan(workbench_snapshot=state.workbench_snapshot)
            
            selected_op_id = plan_result.selected_operator.id if plan_result.selected_operator else "None"
            valid_ops_ids = [op.id for op in plan_result.valid_operators]
            
            logger.info(f"Symbolic Plan: {plan_result.kind} - Selected: {selected_op_id} - Candidates: {valid_ops_ids}")
            
            if recorder:
                recorder.log_event("planning_decision", "SymbolicPlanner", {
                    "kind": plan_result.kind,
                    "selected_operator": selected_op_id,
                    "valid_operators": valid_ops_ids,
                    "reasoning": plan_result.why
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
            if plan_result.kind == "action" and plan_result.selected_operator:
                op = plan_result.selected_operator
                yield StatusUpdate(status=f"Ejecutando operador: {op.description}", step=steps).to_event().to_sse()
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

                # Rebuild Snapshot after action
                try:
                    snapshot = wb_builder.build()
                    state.workbench_snapshot = snapshot.model_dump()
                except Exception as e:
                    logger.error(f"Failed to update workbench snapshot: {e}")

            else:
                # Should not happen
                yield ErrorEvent(error="Unknown Planner State").to_event().to_sse()
                return
        
        yield ErrorEvent(error="Max steps reached in Symbolic Engine").to_event().to_sse()
