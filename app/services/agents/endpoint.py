from __future__ import annotations
from fastapi import APIRouter, Depends
import time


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

from app.services.agents.plan.policy import PolicyGate
from app.services.agents.plan.planner import Planner

from app.services.agents.actions import load_all_actions

load_all_actions()  # make sure verbs/objects are registered

router = APIRouter(prefix="/agent", tags=["agent"])

logger = get_logger(__name__)

llm = LLMClient()

INTENT_SCOPES = {
    "compare_stocks": ["fetch.*", "normalize.*", "llm_explain", "generate.answer"],
    # fallback handled by quick_decision
}

gate = PolicyGate(
  intent_scopes={"qa_intent": ["generate.answer", "compute.summary"]},
  allow_pairs=["generate.*"],
  deny_pairs=["compute.*"]
)

planner = Planner(gate=gate, llm=llm)

executor = ExecutionEngine()

controller = AgentController(planner=planner, executor=executor, max_steps=1)


# --- Endpoint ---
@router.post("/run", response_model=ChatResponse)
def chat(req: ChatRequest, current_user: TokenData = Depends(get_current_user)) -> ChatResponse:
    """Endpoint to run the agent"""

    # 1) Retrieve state
    session_key = f"default:{req.session_id or 'session'}"
    state = GLOBAL_STATE_STORE.get_or_create(session_key)

    # Append user message to inputs.conversation
    state["inputs"].setdefault("conversation", []).append(
        {"role": "user", 
         "content": req.message, 
         "at": time.time()}
    )
    # Bump rev, record event, and mark derived artifacts stale
    state.update_inputs({}, actor="user", note="endpoint.new_message")

    # Debug logs (optional)
    print(f"Received message: {req.message}")
    print(f"Current state rev: {state['rev']}")

    # 2) Detect intent (may return a clarification ChatResponse)
    early_response = detect_intent_or_ask(state, req.message)
    intent_name = state.get("derived", {}).get("intent", {}).get("name")
    print(f"Intent detected: {intent_name}")
    if early_response:
        return early_response

    # 3) Run controller (it should begin/end a run internally)
    final_state = controller.run(state)

    # 4) Safely get last run/step
    runs = final_state.get("ledger", {}).get("runs", [])
    last_step = runs[-1].get("steps", [])[-1] if (runs and runs[-1].get("steps")) else {}

    # Answer from derived.answer.text (fresh if state.is_stale('answer') is False)
    answer_info = final_state.get("derived", {}).get("answer", {}) or {}
    answer_text = answer_info.get("text")

    # Fallback if no answer artifact exists
    if not (answer_text and str(answer_text).strip()):
        # fall back to a minimal acknowledgement with the executed step
        answer_text = f"Ejecutado paso: {last_step.get('name', 'desconocido')}"

    # Intent for response payload
    intent_name = final_state.get("derived", {}).get("intent", {}).get("name")

    # Try to surface a rationale if your engine stored it inside the step result
    planning_reason = None
    if isinstance(last_step, dict):
        planning_reason = (
            last_step.get("result", {}).get("rationale")
            or last_step.get("plan", {}).get("rationale")  # if you later store the plan too
        )

    return ChatResponse(
        answer=answer_text,
        decided_action=last_step.get("name"),
        intent=intent_name,
        state=final_state.snapshot(),
        planning_reason=planning_reason,
    )
