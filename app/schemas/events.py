from __future__ import annotations
import json
from typing import Any, Dict, Literal, Optional, List
from uuid import uuid4
from pydantic import BaseModel, Field
from datetime import datetime

class SSEEvent(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    event: str
    data: Dict[str, Any]
    retry: Optional[int] = None

    def to_sse(self) -> str:
        """Serializes the event to SSE format."""
        lines = [f"id: {self.id}", f"event: {self.event}"]
        
        # Serialize data to JSON
        data_str = json.dumps(self.data, default=str, ensure_ascii=False)
        lines.append(f"data: {data_str}")
        
        if self.retry:
            lines.append(f"retry: {self.retry}")
            
        lines.append("\n") # End of message
        return "\n".join(lines)

class StatusUpdate(BaseModel):
    """Emits readable status updates to the user."""
    status: str
    step: int
    
    def to_event(self) -> SSEEvent:
        return SSEEvent(event="status_update", data=self.model_dump())

class ToolStart(BaseModel):
    """Indicates the start of a visible tool execution."""
    tool_id: str
    tool_name: str
    tool_args: Dict[str, Any]
    
    def to_event(self) -> SSEEvent:
        return SSEEvent(event="tool_start", data=self.model_dump())

class ToolEnd(BaseModel):
    """Result of a tool execution."""
    tool_id: str
    tool_name: str
    result: str
    
    def to_event(self) -> SSEEvent:
        return SSEEvent(event="tool_end", data=self.model_dump())

class AnswerDelta(BaseModel):
    """Fragment of the final answer for streaming."""
    delta: str
    
    def to_event(self) -> SSEEvent:
        return SSEEvent(event="answer_delta", data=self.model_dump())

class StateViewUpdate(BaseModel):
    """Emits the agent's internal mental model (XAI)."""
    view: Dict[str, Any] # AgentViewState dict

    def to_event(self) -> SSEEvent:
        return SSEEvent(event="state_view_update", data=self.model_dump())

class AnswerFinal(BaseModel):
    """Consolidated final answer with metadata."""
    answer: str
    citations: Optional[List[str]] = None
    
    def to_event(self) -> SSEEvent:
        return SSEEvent(event="answer_final", data=self.model_dump())

class ErrorEvent(BaseModel):
    """Controlled errors shown in UI."""
    error: str
    details: Optional[str] = None
    
    def to_event(self) -> SSEEvent:
        return SSEEvent(event="error", data=self.model_dump())

class SessionControl(BaseModel):
    """Technical session events."""
    action: Literal["limit_reached", "session_end", "heartbeat"]
    details: Optional[str] = None
    
    def to_event(self) -> SSEEvent:
        return SSEEvent(event="session_control", data=self.model_dump())
