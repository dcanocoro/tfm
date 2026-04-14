from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.agent.symbolic.knowledge_model import GoalSpec
from app.agent.symbolic.epistemic.invariants import InvariantViolation
from app.agent.symbolic.planning.heuristics import HeuristicTerms
from app.agent.symbolic.planning.sufficiency_evaluator import SufficiencyState


@dataclass
class PlanningState:
    workbench_snapshot: Optional[Dict[str, Any]]
    execution_history: List[str]
    root_goal: Optional[Dict[str, Any]]
    root_goal_spec: Optional[GoalSpec]
    params: Dict[str, Any] = field(default_factory=dict)
    intent_type: Optional[str] = None
    has_draft_answer: bool = False
    has_final_answer: bool = False
    heuristic_value: float = 0.0
    heuristic_terms: Optional[HeuristicTerms] = None
    sufficiency: Optional[SufficiencyState] = None
    active_hypotheses: List[Dict[str, Any]] = field(default_factory=list)
    open_gaps: List[Dict[str, Any]] = field(default_factory=list)
    active_conflicts: List[Dict[str, Any]] = field(default_factory=list)
    invariant_violations: List[InvariantViolation] = field(default_factory=list)


@dataclass
class TargetGoal:
    goal_id: str
    spec: GoalSpec
    params: Dict[str, Any]
    root_goal_uri: Optional[str] = None
    root_goal_id: Optional[str] = None
    is_root: bool = False
