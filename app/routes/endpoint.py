from __future__ import annotations
import asyncio
from fastapi import APIRouter, Depends
from typing import Dict
from sqlalchemy.orm import Session

from app.schemas.agent_schemas import ChatRequest, ChatResponse
from pydantic import BaseModel
from typing import Any
from app.utils.logging.logger import get_logger
from app.db.session import get_db
from app.agent.neural.llm_planner import LLMPlanner
from app.agent.common.executor import ToolExecutor
from app.agent.neural.react_engine import ExecutionEngine
from app.agent.common.memory.belief import BeliefBase
from app.agent.common.memory.retriever import SemanticRetriever
from app.llm_client.llm_client import LLMClient
from app.agent.repositories.sessions import load_state, save_state
from app.tools.neural.context import ToolContext
from app.agent.common.memory.trace_recorder import TraceRecorder
import app.workflows 
from app.agent.neural.registry import WorkflowRegistry
from app.agent.neural.interpreter import StateInterpreter

router = APIRouter(prefix="/agent", tags=["agent"])
logger = get_logger(__name__)

# Singletons for services
llm_client = LLMClient()
planner = LLMPlanner(llm=llm_client)
belief_base = BeliefBase()
executor = ToolExecutor(ctx=ToolContext(belief_base=belief_base, llm_client=llm_client))
retriever = SemanticRetriever(belief_base=belief_base, llm_client=llm_client)
interpreter = StateInterpreter(llm_client=llm_client)
engine = ExecutionEngine(
    planner=planner, 
    executor=executor, 
    retriever=retriever, 
    interpreter=interpreter,
    workflow_registry=WorkflowRegistry(), 
    max_steps=5
)

from fastapi.responses import StreamingResponse, JSONResponse
from app.schemas.events import ErrorEvent

_session_run_locks: dict[str, asyncio.Lock] = {}


def _get_session_lock(session_id: str) -> asyncio.Lock:
    lock = _session_run_locks.get(session_id)
    if lock is None:
        lock = asyncio.Lock()
        _session_run_locks[session_id] = lock
    return lock

@router.post("/run")
async def chat(req: ChatRequest, db: Session = Depends(get_db)):
    """
    Endpoint to run the agent with SSE streaming.
    Supports mode="research" for Neurosymbolic Engine.
    """
    session_id = req.session_id or "default_session"
    session_lock = _get_session_lock(session_id)
    if session_lock.locked():
        return JSONResponse(
            status_code=409,
            content={
                "status": "already_running",
                "detail": f"Session '{session_id}' already has a running agent loop.",
            },
        )
    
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
    
    # Update Context Mode
    state.mode = req.mode or "standard"
    
    # Loguear input inicial
    recorder.log_event("user_input", "API", {"message": req.message, "mode": state.mode})

    # Select Engine
    active_engine = engine # Default
    if state.mode == "research":
        logger.info("Switching to SymbolicEngine (Research Mode)")
        from app.agent.symbolic.symbolic_engine import SymbolicEngine
        # specific instance for this request? 
        # SymbolicEngine is lightweight (mostly Logic), but needs services.
        # We can instantiate here.
        active_engine = SymbolicEngine(retriever, executor)

    async def event_generator():
        final_answer = ""
        async with session_lock:
            try:
                # 3. Run Engine (Async Stream)
                # Both engines must support astream_loop with compatible signature
                if state.mode == "research":
                    async for event_sse in active_engine.astream_loop(
                        user_input=state.input,
                        session_id=state.session_id,
                        recorder=recorder,
                    ):
                        yield event_sse
                else:
                    async for event_sse in active_engine.astream_loop(state, recorder):
                        yield event_sse

                # Success
                recorder.end_trace(status="success")

                # Extract final answer from ledger
                if state.mode == "research" and getattr(active_engine, "last_answer", None):
                    final_answer = str(getattr(active_engine, "last_answer"))
                elif state.ledger and state.ledger[-1].action.tool_name == "finish":
                    final_answer = state.ledger[-1].result
                else:
                    final_answer = "Stream ended without finish."

            except Exception as e:
                recorder.log_event("error", "Engine", {"error": str(e)})
                recorder.end_trace(status="error")
                yield ErrorEvent(error=str(e)).to_event().to_sse()
                final_answer = f"Error: {str(e)}"
            finally:
                # 4. Save State to DB (Persistence)
                try:
                    save_state(db, state, final_answer)
                except Exception as e:
                    logger.error(f"Failed to save state: {e}")

    return StreamingResponse(
        event_generator(), 
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive"
        }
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
