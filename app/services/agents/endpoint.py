from __future__ import annotations
from fastapi import APIRouter, Depends


from app.schemas.agent_schemas import ChatRequest, ChatResponse
from app.db.session import get_db
from app.utils.logging.logger import get_logger
from app.utils.config import Settings
from app.user_management.services.auth import get_current_user
from app.user_management.schemas.token import TokenData

from app.services.agents.agent_state import GLOBAL_STATE_STORE
from app.services.agents.agent_controller import AgentController
from app.services.agents.intent.detect_intent import detect_intent_or_ask
from app.services.agents.llm_client.llm_client import LLMClient
from app.services.agents.actions.execution_engine import ExecutionEngine
import app.services.agents.actions.action_generate_answer

from app.services.agents.plan.policy import PolicyGate
from app.services.agents.plan.planner import Planner

router = APIRouter(prefix="/agent", tags=["agent"])

logger = get_logger(__name__)

llm = LLMClient()

INTENT_SCOPES = {
    "compare_stocks": ["fetch.*", "normalize.*", "llm_explain", "generate.answer"],
    # fallback handled by quick_decision
}

gate = PolicyGate(
    intent_scopes=INTENT_SCOPES,
    allow_actions=None,
    deny_actions=None,
    force_terminal_on_last_step=True,
    max_steps_total=1,
)

planner = Planner(gate=gate, llm=llm)

executor = ExecutionEngine()

controller = AgentController(planner=planner, executor=executor, max_steps=1)

# --- Endpoint ---
@router.post("/run", response_model=ChatResponse)
def chat(req: ChatRequest,
         current_user: TokenData = Depends(get_current_user)):
    """Endpoint to run the agent"""

    # 1. Retreive state
    session_key = f"default:{req.session_id or 'session'}"
    state = GLOBAL_STATE_STORE.get_or_create(session_key)
    state["conversation"].append({"role": "user", "content": req.message})
    print(f"Received message: {req.message}")
    print(f"Current state: {state}")

    # 2. Detect intent
    early_response = detect_intent_or_ask(state, req.message)
    print(f"Intent detected: {state.get('intent')}")
    if early_response:
        return early_response

    # 3. Run controller
    final_state = controller.run(state)
    last_step = final_state["history_steps"][-1] if final_state["history_steps"] else {}
    answer = final_state.get("last_answer") or f"Ejecutado paso: {last_step.get('name')}"

    return ChatResponse(
        answer=answer,
        decided_action=last_step.get("name"),
        intent=final_state.get("intent"),
        state=final_state.snapshot(),
        planning_reason=last_step.get("rationale")
    )
