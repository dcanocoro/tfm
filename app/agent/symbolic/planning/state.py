from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from app.agent.symbolic.epistemic.invariants import InvariantViolation
from app.agent.symbolic.planning.heuristics import HeuristicEvaluation
from app.agent.symbolic.planning.sufficiency_evaluator import SufficiencyState


@dataclass
class PlanningState:
    execution_history: List[str]
    heuristic: Optional[HeuristicEvaluation] = None
    sufficiency: Optional[SufficiencyState] = None
    active_hypotheses: List[Dict[str, Any]] = field(default_factory=list)
    open_gaps: List[Dict[str, Any]] = field(default_factory=list)
    active_conflicts: List[Dict[str, Any]] = field(default_factory=list)
    invariant_violations: List[InvariantViolation] = field(default_factory=list)
