from __future__ import annotations
from fastapi import APIRouter
from typing import Dict

from app.schemas.agent_schemas import ChatRequest, ChatResponse
from app.utils.logging.logger import get_logger

# New Core Imports
from app.agent.core.state import AgentState, StepResult
from app.agent.core.planner import LLMPlanner
from app.agent.core.executor import ToolExecutor
from app.agent.core.engine import ExecutionEngine
from app.agent.llm_client.llm_client import LLMClient

router = APIRouter(prefix="/agent", tags=["agent"])
logger = get_logger(__name__)

# Singletons for services
llm_client = LLMClient()
planner = LLMPlanner(llm=llm_client)
executor = ToolExecutor()
engine = ExecutionEngine(planner=planner, executor=executor, max_steps=5)

# Simple in-memory store for the new AgentState (Pydantic models)
# key: session_id -> AgentState
NEW_STATE_STORE: Dict[str, AgentState] = {}

@router.post("/run", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    """Endpoint to run the agent (Refactored Core)"""
    
    session_id = req.session_id or "default_session"
    
    # 1. Load or Create State
    if session_id in NEW_STATE_STORE:
        state = NEW_STATE_STORE[session_id]
        # "Conversation History" support:
        # We must decide what to do with the *previous* input/processing.
        # For this MVP, we will assume 'ledger' holds the history of actions.
        # We simply update the input to the NEW user query.
        # Ideally, we should archive the old input into a history list in scratchpad.
        if state.input:
            if "conversation_history" not in state.scratchpad:
                state.scratchpad["conversation_history"] = []
            
            # Simple archive of previous turn
            state.scratchpad["conversation_history"].append({
                "input": state.input,
                # capturing the *last* known result from the ledger might be complex without explicit turn tracking
                # but the planner will see the full ledger anyway.
            })
            
        state.input = req.message
    else:
        state = AgentState(
            input=req.message,
            session_id=session_id
        )

    # 2. Run Engine
    # The engine runs the loop and returns the final answer string.
    # It mutates state.ledger variables in place.
    final_answer = engine.loop(state)

    # 3. Save State
    NEW_STATE_STORE[session_id] = state

    # 4. Construct Response for Frontend
    # Mapping new mechanics to the old ChatResponse schema
    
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
