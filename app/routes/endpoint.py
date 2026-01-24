from __future__ import annotations
from fastapi import APIRouter, Depends
from typing import Dict
from sqlalchemy.orm import Session

from app.schemas.agent_schemas import ChatRequest, ChatResponse
from pydantic import BaseModel
from typing import Any
from app.utils.logging.logger import get_logger
from app.db.session import get_db
from app.agent.core.state import AgentState, StepResult
from app.agent.core.planner import LLMPlanner
from app.agent.core.executor import ToolExecutor
from app.agent.core.engine import ExecutionEngine
from app.agent.core.belief import BeliefBase
from app.agent.core.retriever import SemanticRetriever
from app.agent.llm_client.llm_client import LLMClient
from app.agent.repositories.sessions import load_state, save_state
from app.agent.tools.context import ToolContext
from app.agent.core.trace_recorder import TraceRecorder
import app.agent.workflows 
from app.agent.core.workflow_registry import WorkflowRegistry

router = APIRouter(prefix="/agent", tags=["agent"])
logger = get_logger(__name__)

# Singletons for services
llm_client = LLMClient()
planner = LLMPlanner(llm=llm_client)
belief_base = BeliefBase(rdf_source="ontology.ttl")
executor = ToolExecutor(ctx=ToolContext(belief_base=belief_base, llm_client=llm_client))
retriever = SemanticRetriever(belief_base=belief_base, llm_client=llm_client)
engine = ExecutionEngine(planner=planner, executor=executor, retriever=retriever, workflow_registry=WorkflowRegistry(), max_steps=5)

@router.post("/run", response_model=ChatResponse)
def chat(req: ChatRequest, db: Session = Depends(get_db)) -> ChatResponse:
    """
    Endpoint to run the agent
    - 1. Load or Create State from DB
    - 2. Run Engine
    - 3. Save State to DB
    - 4. Construct Response for Frontend
    """
    
    session_id = req.session_id or "default_session"
    
    # 1. Instanciar Recorder
    recorder = TraceRecorder(db, session_id)
    trace_id = recorder.start_trace()

    # 2. Load or Create State from DB
    state = load_state(db, session_id)

    # "Conversation History" support:
    if state.input:
        state.scratchpad.setdefault("conversation_history", []).append({
            "input": state.input,
        })

    state.input = req.message
    
    # Loguear input inicial
    recorder.log_event("user_input", "API", {"message": req.message})

    try:
        # 3. Run Engine
        # The engine runs the loop and returns the final answer string.
        # It mutates state.ledger variables in place.
        final_answer = engine.loop(state, recorder)
        recorder.end_trace(status="success")
    except Exception as e:
        recorder.log_event("error", "Engine", {"error": str(e)})
        recorder.end_trace(status="error")
        raise e

    # 4. Save State to DB
    save_state(db, state, final_answer)

    # 5. Construct Response for Frontend
    # Find last action if any
    last_action_name = None
    last_rationale = None
    if state.ledger:
        last_step = state.ledger[-1]
        last_action_name = last_step.action.tool_name
        last_rationale = last_step.rationale
    
    # Snapshot for debug
    state_snapshot = state.to_dict()

    return ChatResponse(
        answer=final_answer,
        decided_action=last_action_name,
        intent="general", # Generic intent since we removed explicit detector
        state=state_snapshot,
        planning_reason=last_rationale,
    )

class WorkflowRequest(BaseModel):
    workflow_id: str
    params: Dict[str, Any] = {}
    session_id: str | None = None

@router.post("/workflows/run")
def run_workflow_endpoint(req: WorkflowRequest, db: Session = Depends(get_db)):
    """
    Executes a deterministic workflow sequence.
    """
    session_id = req.session_id or "default_workflow_session"
    
    # 1. Start Trace
    recorder = TraceRecorder(db, session_id)
    recorder.start_trace()
    
    # 2. Init State
    state = load_state(db, session_id)
    
    try:
        # 3. Run Workflow
        final_result = engine.run_workflow(req.workflow_id, req.params, state, recorder)
        recorder.end_trace(status="success")
        
        # 4. Save State (Success)
        save_state(db, state, final_result)
        
        return {
            "workflow_id": req.workflow_id,
            "status": "success",
            "result": final_result,
            "trace_id": recorder.trace.id if recorder.trace else None
        }
        
    except Exception as e:
        recorder.log_event("error", "API", {"error": str(e)})
        recorder.end_trace(status="error")
        
        # 4. Save State (Partial/Failure) - Important for atomic steps persistence
        save_state(db, state, f"Workflow failed: {str(e)}")
        
        return {
            "workflow_id": req.workflow_id,
            "status": "error",
            "error": str(e)
        }
