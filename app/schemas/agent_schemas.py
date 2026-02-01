from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    user_feedback: Optional[float] = Field(
        None, ge=-1.0, le=1.0, description="Refuerzo explícito del usuario (-1 a 1)"
    )
    mode: Optional[str] = Field("standard", description="Modo de ejecución: 'standard' (ReAct) o 'research' (Symbolic)")
    session_id: Optional[str] = Field(None, description="Identificador de sesión (para múltiples hilos)")


class ChatResponse(BaseModel):
    answer: Optional[str]
    decided_action: Optional[str]
    intent: Optional[str]
    state: Dict[str, Any]
    planning_reason: Optional[str]
    reward: Optional[float] = None
    planner_candidates: Optional[List[Dict[str, Any]]] = None
