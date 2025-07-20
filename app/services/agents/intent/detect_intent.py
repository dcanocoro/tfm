from typing import Dict, Any, Optional
from app.services.agents.schemas import ChatRequest, ChatResponse

from app.services.agents.intent.intent_llm import LLMIntentDetector
from app.services.agents.agent_state import AgentState
from app.services.agents.intent.intent_rules import generate_rule_candidates
from app.services.agents.llm_client import LLMClient




intent_detector = LLMIntentDetector(LLMClient())

def detect_intent_or_ask(state: AgentState, message: str) -> Optional[ChatResponse]:
    rule_candidates = generate_rule_candidates(message)
    result = intent_detector.detect(message, state, rule_candidates)
    if not result:
        return ChatResponse(
            answer="No he podido identificar lo que necesitas.",
            decided_action=None,
            intent=None,
            state=state.snapshot(),
            planning_reason="intent no detectado"
        )
    state["intent"] = result["primary_intent"]
    state["slots"].update(result["slots"])
    state["meta"].update({
        "intent_confidence": result["confidence"],
        "intent_strategy": result["detection_strategy"]
    })
    if result.get("missing_slots"):
        return ChatResponse(
            answer=result.get("clarification_prompt"),
            decided_action=None,
            intent=result["primary_intent"],
            state=state.snapshot(),
            planning_reason="falta completar slots"
        )
    return None  # seguimos con ejecución