from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from app.agent.symbolic.epistemic.invariants import InvariantViolation
from app.agent.symbolic.planning.heuristics import HeuristicEvaluation
from app.agent.symbolic.planning.sufficiency_evaluator import SufficiencyState

class WorkbenchSnapshot(BaseModel):
    """
    Represents a compact view of the agent's current deliberative state.
    Derived from the Workbench RDF graph.
    """
    latest_user_message: Optional[str] = None
    focus: Optional[str] = None
    gaps: List[str] = Field(default_factory=list)
    candidates: List[str] = Field(default_factory=list)
    root_question: Optional[Dict[str, Any]] = None
    subquestions: List[Dict[str, Any]] = Field(default_factory=list)
    hypotheses: List[Dict[str, Any]] = Field(default_factory=list)
    conflicts: List[Dict[str, Any]] = Field(default_factory=list)
    has_final_answer: bool = False
    active_response_type: Optional[str] = None
    active_draft_exists: bool = False
    execution_history: List[str] = Field(default_factory=list)
    heuristic: Optional[HeuristicEvaluation] = None
    sufficiency: Optional[SufficiencyState] = None
    epistemic_summary: Dict[str, int] = Field(default_factory=dict)
    active_hypotheses: List[Dict[str, Any]] = Field(default_factory=list)
    open_gaps: List[Dict[str, Any]] = Field(default_factory=list)
    active_conflicts: List[Dict[str, Any]] = Field(default_factory=list)
    invariant_violations: List[InvariantViolation] = Field(default_factory=list)
