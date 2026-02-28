from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

class ActiveGoal(BaseModel):
    id: str
    uri: Optional[str] = None
    goal_type: str
    priority: float
    state: str = "Open"
    params: Dict[str, Any] = Field(default_factory=dict)

class ConversationIntent(BaseModel):
    summary: str
    risk_level: Optional[str] = None
    sectors: List[str] = Field(default_factory=list)
    intent_type: Optional[str] = None
    normalized_intent_type: Optional[str] = None
    ticker: Optional[str] = None

class WorkbenchSnapshot(BaseModel):
    """
    Represents a compact view of the agent's current deliberative state.
    Derived from the Workbench RDF graph.
    """
    active_goals: List[ActiveGoal] = Field(default_factory=list)
    intent: Optional[ConversationIntent] = None
    focus: Optional[str] = None
    gaps: List[str] = Field(default_factory=list)
    candidates: List[str] = Field(default_factory=list)
    policy_state: Optional[str] = None
    has_final_answer: bool = False
    active_response_type: Optional[str] = None
    active_draft_exists: bool = False
