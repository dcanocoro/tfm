from __future__ import annotations
from typing import List, Dict, Any, Optional, Union
from pydantic import BaseModel, Field

class Action(BaseModel):
    tool_name: str
    tool_args: Dict[str, Any]

class StepResult(BaseModel):
    action: Action
    result: str  # The output from the executor is a string
    rationale: Optional[str] = None # Optional thinking process

class AgentState(BaseModel):
    input: str
    ledger: List[StepResult] = Field(default_factory=list)
    scratchpad: Dict[str, Any] = Field(default_factory=dict)
    
    # Operation Mode
    mode: str = "standard"
    
    # Metadata for database persistence / session management
    session_id: Optional[str] = None
    
    # BDI: Context snapshot from BeliefBase
    belief_context: Optional[str] = None

    # Cognitive State (Workbench)
    workbench_snapshot: Optional[Dict[str, Any]] = None
    intent: Optional[Dict[str, Any]] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> AgentState:
        return cls.model_validate(data)

class AgentViewState(BaseModel):
    """
    Represents the agent's internal "mental model" or interpretation of the situation.
    This is exposed to the frontend for XAI purposes.
    """
    summary: str = Field(..., description="Narrative summary of the current situation")
    attention_focus: List[str] = Field(..., description="List of specific entities or concepts the agent is prioritizing")
    confidence_level: float = Field(..., description="Certainty metric (0.0 - 1.0)", ge=0.0, le=1.0)
    hypothesis: str = Field(..., description="Current assumption the agent is trying to validate")
