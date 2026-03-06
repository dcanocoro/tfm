from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

class ActiveGoal(BaseModel):
    id: str
    uri: Optional[str] = None
    goal_type: str
    priority: float
    state: str = "Open"
    params: Dict[str, Any] = Field(default_factory=dict)

class GoalActivationMeta(BaseModel):
    goal_id: Optional[str] = None
    summary: Optional[str] = None
    artifact_type: Optional[str] = None
    ambiguous: bool = False
    confidence: Optional[float] = None


class ArtifactSectionState(BaseModel):
    id: str
    label: str
    required: bool = True
    status: str = "missing"


class ActiveArtifact(BaseModel):
    uri: Optional[str] = None
    artifact_type_id: str
    completion_condition: Optional[str] = None
    max_depth_hint: Optional[int] = None
    sections: List[ArtifactSectionState] = Field(default_factory=list)

class ControlFactSnapshot(BaseModel):
    facts: Dict[str, Any] = Field(default_factory=dict)


class WorkbenchSnapshot(BaseModel):
    """
    Represents a compact view of the agent's current deliberative state.
    Derived from the Workbench RDF graph.
    """
    active_goals: List[ActiveGoal] = Field(default_factory=list)
    activation: Optional[GoalActivationMeta] = None
    latest_user_message: Optional[str] = None
    focus: Optional[str] = None
    gaps: List[str] = Field(default_factory=list)
    candidates: List[str] = Field(default_factory=list)
    policy_state: Optional[str] = None
    has_final_answer: bool = False
    active_response_type: Optional[str] = None
    active_draft_exists: bool = False
    active_artifact: Optional[ActiveArtifact] = None
    control_facts: Dict[str, Any] = Field(default_factory=dict)
    execution_history: List[str] = Field(default_factory=list)
