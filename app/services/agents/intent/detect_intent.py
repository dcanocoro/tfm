# intent/simplified_intent.py
"""
Simplified semantic intent detection module using OpenAI's structured output API.

Responsibilities:
-----------------
* `IntentDetector.detect()` → core LLM-based intent detection logic.
* `IntentResult` → structured output format.
* `detect_intent_or_ask()` → helper to mutate `AgentState` and return clarification if needed.

Drop-in usage:
--------------
>>> from app.services.agents.intent.simplified_intent import detect_intent_or_ask
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, ValidationError

from app.services.agents.agent_state import AgentState
from app.services.agents.intent.intent_specs import INTENT_SPECS
from app.services.agents.llm_client.llm_client import LLMClient
from app.schemas.agent_schemas import ChatResponse

# ---------------------------------------------------------------------------
# Structured return type
# ---------------------------------------------------------------------------
class IntentResult(BaseModel):
    primary_intent: str
    slots: Dict[str, Any]
    confidence: float
    missing_slots: List[str] = Field(default_factory=list)
    clarification_prompt: Optional[str] = None
    strategy: str = "llm_semantic"

# ---------------------------------------------------------------------------
# IntentDetector – 
# ---------------------------------------------------------------------------
class IntentDetector:
    def __init__(self, llm: Optional[LLMClient] = None):
        self._llm = llm or LLMClient()
        self._cache: Dict[str, IntentResult] = {}
        
    def detect(self, message: str, state: AgentState, max_attempts: int = 2) -> Optional[IntentResult]:
        message = (message or "").strip()
        if not message:
            return None

        prior_slots: Dict[str, Any] = state["inputs"].get("slots", {})
        cache_key = self._hash(message, prior_slots)
        if cache_key in self._cache:
            return self._cache[cache_key]

        payload = {
            "message": message,
            "prior_slots": prior_slots,
            "intent_specs": [
                {
                    "name": spec.name,
                    "description": spec.description,
                    "slot_schema": spec.slot_schema,
                }
                for spec in INTENT_SPECS.values()
            ],
        }

        system_prompt = (
            "Eres un clasificador de intents. Devuelve solo intents definidos en 'intent_specs'. "
            "Tu salida debe ser en formato JSON válido (JSON object), sin texto adicional. "
            "El objeto JSON debe contener las claves: 'primary_intent', 'slots', 'confidence', 'missing_slots'. "
            "Si faltan datos requeridos, inclúyelos en 'missing_slots' y sugiere un 'clarification_prompt'."
        )

        for attempt in range(max_attempts):
            try:
                response = self._llm.chat(
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                    ],
                    response_format={"type": "json_object"}
                )
                print(f"LLM response: {response['message'].content}")
                raw_data = json.loads(response["message"].content)
                result = self._post_process(raw_data, prior_slots)
                self._cache[cache_key] = result
                return result
            except (json.JSONDecodeError, ValidationError, Exception) as e:
                continue  # Silently retry, or log error here if desired

        # Si todos los intentos fallan → fallback
        return IntentResult(
            primary_intent="fallback_intent",
            slots={},
            confidence=0.0,
            missing_slots=[],
            clarification_prompt=None,
            strategy="llm_fallback"
        )

    def _post_process(self, args: Dict[str, Any], prior_slots: Dict[str, Any]) -> IntentResult:
        slots = {**prior_slots, **args.get("slots", {})}
        intent_name = args.get("primary_intent")
        spec = INTENT_SPECS.get(intent_name)
        missing: List[str] = args.get("missing_slots") or []

        if spec:
            for slot_name, meta in spec.slot_schema.items():
                if slot_name == "tickers" and slot_name in slots:
                    patt = re.compile(meta.get("pattern", ".*"))
                    clean = [t.upper() for t in slots[slot_name] if patt.match(t.upper())]
                    slots[slot_name] = clean
                    if len(clean) < meta.get("min_items", 0):
                        missing.append(slot_name)
                if meta.get("required") and not slots.get(slot_name):
                    if slot_name not in missing:
                        missing.append(slot_name)

        return IntentResult(
            primary_intent=intent_name,
            slots=slots,
            confidence=args.get("confidence", 0.0),
            missing_slots=list(set(missing)),
            clarification_prompt=args.get("clarification_prompt"),
        )

    @staticmethod
    def _hash(message: str, prior_slots: Dict[str, Any]) -> str:
        return hashlib.md5(json.dumps({"m": message, "s": prior_slots}, sort_keys=True).encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Entry point for the agent execution loop or API
# ---------------------------------------------------------------------------
DEFAULT_DETECTOR = IntentDetector()

def detect_intent_or_ask(state: AgentState, message: str, detector: IntentDetector | None = None) -> Optional[ChatResponse]:
    
    # 1. Call intent detector
    detector = detector or DEFAULT_DETECTOR
    result = detector.detect(message, state)

    if not result:
        return ChatResponse(
            answer="Lo siento, no he podido identificar lo que necesitas.",
            decided_action=None,
            intent=None,
            state=state.snapshot(),
            planning_reason="intent no detectado",
        )

    # 2. Store system-derived intent in state
    state.set_intent(name=result.primary_intent, 
                     confidence=result.confidence, 
                     strategy=result.strategy)

    # 3. Merge detected/filled slots into inputs.slots and bump rev, events, provenance
    if result.slots:
        state.update_inputs(
            changes={"slots": result.slots}, 
            actor="system", 
            note="intent.fill_slots")

    # 4. Check for missing slots
    if result.missing_slots:
        return ChatResponse(
            answer=result.clarification_prompt or "¿Podrías aportar la información que falta?",
            decided_action=None,
            intent=result.primary_intent,
            state=state.snapshot(),
            planning_reason="falta completar slots",
        )

    return None
