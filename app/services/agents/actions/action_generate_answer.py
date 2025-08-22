from __future__ import annotations
from typing import Any, Dict
from pydantic import BaseModel

from app.services.agents.actions.base_action import ACTION_REGISTRY, ActionSpec
from app.services.agents.agent_state import AgentState
from app.services.agents.llm_client.llm_client import LLMClient
from app.utils.logging.logger import get_logger

logger = get_logger(__name__)

class GenerateAnswerArgs(BaseModel):
    # keep empty for now; extend later (e.g., style, length)
    pass

def exec_generate_answer(payload: Dict[str, Any]) -> Dict[str, Any]:
    state: AgentState = payload["state"]
    logger.info("generate.answer:start")

    # 1. Prepare data
    conversation = state.get("conversation", [])
    last_user_msg = conversation[-1]["content"] if conversation else ""

    # 2. Build prompt
    messages = [
        {"role": "system", "content": "You are a helpful assistant. Answer succinctly."},
        {"role": "user", "content": last_user_msg}
    ]

    # 3. Call LLM
    llm = LLMClient()
    resp = llm.chat(messages)
    text = getattr(resp.get("message"), "content", "") or ""
    
    # 4. Extract text
    state["last_answer"] = text
    state.setdefault("working_memory", {}).setdefault("generated", {})["answer"] = text

    logger.info("generate.answer:end")
    return {"type": "step", "text": text}

# Register
ACTION_REGISTRY.register(ActionSpec(
    name="generate.answer",
    description="Produce a direct, user-facing answer to the last message.",
    args_model=GenerateAnswerArgs,
    executor=exec_generate_answer,
    category="generate",
    requires=[],  # no preconditions
    produces=["working_memory.generated.answer", "last_answer"],
    capability_tags=["llm"],
    risk_tier="low",
    estimated_latency_ms=300,
    estimated_cost_tokens=120,
))
