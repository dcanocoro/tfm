# app/services/agents/agent_state.py
from __future__ import annotations
from typing import Any, Dict, List
import time
import threading
import json

__all__ = [
    "AgentState", "AgentStateStore", "GLOBAL_STATE_STORE"
]

class AgentState(dict):
    """Estado observable y acumulado del agente.
    Deriva de dict para serialización directa (JSON) y flexibilidad.
    """
    def __init__(self, **kwargs):
        super().__init__()
        # Inicialización idempotente
        self["conversation"]: List[Dict[str, str]] = kwargs.get("conversation", [])
        self["intent"] = kwargs.get("intent")
        self["slots"] = kwargs.get("slots", {})
        self["user"] = kwargs.get("user", {"risk_profile": None})
        self["history_steps"]: List[Dict[str, Any]] = kwargs.get("history_steps", [])
        self["meta"] = kwargs.get("meta", {
            "cost_tokens": 0,
            "start_time": time.time(),
            "intent_confidence": None,
            "intent_strategy": None,
            "intent_history": [],
            "intent_trace": None
        })
        self["working_memory"] = kwargs.get("working_memory", {})  # volátil
        self["subworkflow_progress"] = kwargs.get("subworkflow_progress", {})
        self["last_answer"] = kwargs.get("last_answer")
        self["session_id"] = kwargs.get("session_id")

    # Features para la política aprendida / bandit (extensible)
    def feature_vector(self) -> Dict[str, Any]:
        return {
            "intent": self.get("intent"),
            "slots_filled": len(self.get("slots", {})),
            "risk_profile": self.get("user", {}).get("risk_profile"),
            "cost_tokens": self["meta"].get("cost_tokens", 0),
            "executed_steps": len(self["history_steps"]),
        }

    def snapshot(self) -> Dict[str, Any]:
        # Excluye campos volátiles pesados
        exclude = {"working_memory"}
        return {k: v for k, v in self.items() if k not in exclude}

    def to_jsonable(self) -> Dict[str, Any]:
        return json.loads(json.dumps(self.snapshot()))  # deep copy básica
    

class AgentStateStore:
    """Store concurrente in‑memory + interfaz de persistencia.
    Para producción: reemplazar con Redis / tabla agent_sessions.
    """
    def __init__(self):
        self._lock = threading.RLock()
        self._states: Dict[str, AgentState] = {}

    def get_or_create(self, key: str) -> AgentState:
        with self._lock:
            if key not in self._states:
                self._states[key] = AgentState(session_id=key)
            return self._states[key]

    def set(self, key: str, state: AgentState):
        with self._lock:
            self._states[key] = state

    def serialize_all(self) -> Dict[str, Any]:  # util debug
        with self._lock:
            return {k: s.snapshot() for k, s in self._states.items()}


# Instancia global (fallback). En multi‑proceso usar almacenamiento externo.
GLOBAL_STATE_STORE = AgentStateStore()