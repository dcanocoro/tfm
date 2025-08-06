import json
import hashlib
import time
from typing import List, Dict, Any, Optional

from app.services.agents.intent.intent_specs import INTENT_SPECS
from app.services.agents.intent.intent_rules import CandidateIntent
from app.services.agents.agent_state import AgentState
from app.services.agents.llm_client.llm_client import LLMClient

FAST_ACCEPT_THRESHOLD = 0.90
FALLBACK_THRESHOLD = 0.60
MIN_FINAL_CONFIDENCE = 0.55

FUNCTIONS = [{
    "name": "set_intent",
    "description": "Selecciona intent y devuelve slots/missing/confidence.",
    "parameters": {
        "type": "object",
        "properties": {
            "primary_intent": {"type": "string"},
            "secondary_intents": {"type": "array", "items": {"type": "string"}},
            "slots": {"type": "object"},
            "missing_slots": {"type": "array", "items": {"type": "string"}},
            "confidence": {"type": "number"},
            "clarification_prompt": {"type": "string"},
            "reasoning": {"type": "string"}
        },
        "required": ["primary_intent", "slots", "confidence"]
    }
}]

class LLMIntentDetector:
    def __init__(self, llm_client: Optional[LLMClient] = None):
        self.llm = llm_client or LLMClient()
        self.cache: Dict[str, Dict[str, Any]] = {}

    def _hash(self, message: str, prior_slots: Dict[str, Any]) -> str:
        return hashlib.md5(json.dumps({"m": message, "s": prior_slots}, sort_keys=True).encode()).hexdigest()[:16]

    def detect(self, message: str, state: AgentState, rule_candidates: List[CandidateIntent]) -> Optional[Dict[str, Any]]:
        prior_slots = state.get("slots", {})

        # Fast path
        if len(rule_candidates) == 1:
            rc = rule_candidates[0]
            if rc.rule_confidence >= FAST_ACCEPT_THRESHOLD and self._slots_complete(rc.raw_slots, rc.name):
                return {
                    "primary_intent": rc.name,
                    "slots": self._merge_slots(prior_slots, rc.raw_slots),
                    "confidence": rc.rule_confidence,
                    "missing_slots": [],
                    "detection_strategy": "fast_rule",
                }

        cache_key = self._hash(message, prior_slots)
        if cache_key in self.cache:
            cached = dict(self.cache[cache_key])
            cached["detection_strategy"] = "cache"
            return cached

        payload = {
            "message": message,
            "prior_slots": prior_slots,
            "candidates": [c.__dict__ for c in rule_candidates],
            "intent_specs": [
                {
                    "name": spec.name,
                    "description": spec.description,
                    "slot_schema": spec.slot_schema
                } for spec in INTENT_SPECS.values() if (not rule_candidates or any(c.name == spec.name for c in rule_candidates))
            ]
        }

        system = (
            "Eres un clasificador de intents financiero. Escoge solo intents listados. "
            "Fusiona slots previos + candidatos. Si faltan slots requeridos inclúyelos en missing_slots y genera clarification_prompt."
        )

        try:
            start = time.time()
            resp = self.llm.chat([
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}
            ], functions=FUNCTIONS)
            print(f"LLM response: {resp['message']}")
            latency_ms = int(resp["latency"] * 1000)
            msg = resp["message"]
        except Exception as e:
            # Fallback si LLM falla
            return self._fallback(rule_candidates, prior_slots, str(e))

        if getattr(msg, "function_call", None):
            import json as _json
            args = _json.loads(msg.function_call.arguments)
            # Combinar confianza con rule si existe candidato mismo nombre
            rule_conf = 0
            for c in rule_candidates:
                if c.name == args.get("primary_intent"):
                    rule_conf = max(rule_conf, c.rule_confidence)
            llm_conf = args.get("confidence", 0)
            combined = 1 - (1 - llm_conf) * (1 - rule_conf)
            result = {
                **args,
                "confidence": combined,
                "slots": self._merge_slots(prior_slots, args.get("slots", {})),
                "latency_ms": latency_ms,
                "detection_strategy": "llm_adjudicated"
            }
            result = self._validate_slots(result)
            self.cache[cache_key] = dict(result)
            return result

        # Si no hubo function_call → fallback
        return self._fallback(rule_candidates, prior_slots, reason="no_function_call")

    def _fallback(self, rule_candidates: List[CandidateIntent], prior_slots: Dict[str, Any], reason: str):
        if rule_candidates:
            best = max(rule_candidates, key=lambda c: c.rule_confidence)
            if best.rule_confidence >= FALLBACK_THRESHOLD:
                return {
                    "primary_intent": best.name,
                    "slots": self._merge_slots(prior_slots, best.raw_slots),
                    "confidence": best.rule_confidence,
                    "missing_slots": [],
                    "detection_strategy": f"rule_fallback:{reason}",
                }
        return None

    def _merge_slots(self, prior: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
        merged = dict(prior)
        for k, v in new.items():
            if k == "tickers":
                prev = set(merged.get(k, []))
                prev.update(s.upper() for s in v)
                merged[k] = list(prev)
            else:
                merged[k] = v
        return merged

    def _slots_complete(self, slots: Dict[str, Any], intent_name: str) -> bool:
        spec = INTENT_SPECS.get(intent_name)
        if not spec:
            return True
        schema = spec.slot_schema
        for slot, meta in schema.items():
            if meta.get("required"):
                if slot not in slots or not slots[slot]:
                    return False
                if slot == "tickers" and len(slots[slot]) < meta.get("min_items", 0):
                    return False
        return True

    def _validate_slots(self, result: Dict[str, Any]) -> Dict[str, Any]:
        spec = INTENT_SPECS.get(result.get("primary_intent"))
        if not spec:
            return result
        slots = result.get("slots", {})
        missing = []
        for slot, meta in spec.slot_schema.items():
            if meta.get("required"):
                if slot not in slots or not slots[slot]:
                    missing.append(slot)
                    continue
            if slot == "tickers" and slot in slots:
                import re
                patt = re.compile(meta.get("pattern", ".*"))
                clean = [t for t in slots[slot] if patt.match(t)]
                slots[slot] = clean
                if len(clean) < meta.get("min_items", 0):
                    if slot not in missing:
                        missing.append(slot)
        if missing:
            result["missing_slots"] = missing
            if not result.get("clarification_prompt"):
                result["clarification_prompt"] = "Por favor indica al menos dos tickers válidos (ej: AAPL, MSFT)."
        else:
            result["missing_slots"] = []
        result["slots"] = slots
        return result