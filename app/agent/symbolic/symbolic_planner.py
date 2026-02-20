from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any
import logging


# Valid Goals and Operators linked to Ontology
from app.agent.symbolic.ontology import GOALS, OPERATORS, OperatorSpec

logger = logging.getLogger(__name__)

@dataclass
class SymbolicPlanResult:
    """
    Result of the Planning Step (MVP).
    Contains not just the decision, but the context (alternatives).
    """
    kind: str # "action", "finish", "fail"
    selected_operator: Optional[OperatorSpec] = None
    valid_operators: List[OperatorSpec] = field(default_factory=list)
    answer: Optional[str] = None
    why: str = ""

# Simple Priority Map for Tie-Breaking (MVP Heuristic)
# Higher number = Higher priority
PRIORITY_MAP = {
    "ExtractInvestorProfile": 100,
    "FormulateStrategy": 90,
    "BuildUniverse": 80,
    "WebSearchCompany": 75,
    "AnalyzeUniverse": 70,
    "GenerateThesis": 60 
}

class SymbolicPlanner:
    """
    Component 2.1: The Symbolic Planner (MVP).
    
    Algorithm:
    1. Check Goals -> If met, Finish.
    2. Generate Candidates (A_valid) -> Check all preconditions.
    3. Select One -> Use heuristic (Priority Map).
    """
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base
        self.operators = OPERATORS
        self.goals = GOALS

    def plan(self, workbench_snapshot: Optional[Dict[str, Any]] = None) -> SymbolicPlanResult:
        """
        Determines the next step.
        Args:
            workbench_snapshot: Optional state from Workbench (for future integration).
        """
        # ---------------------------------------------------------
        # Step A: Check Goals
        # ---------------------------------------------------------
        all_goals_met = True
        missing_goals = []
        for goal in self.goals:
            is_met = self.belief_base.ask(goal["condition"])
            if not is_met:
                all_goals_met = False
                missing_goals.append(goal['id'])
                # Greedy: If any fundamental goal is missing, we are not done.
        
        if all_goals_met:
            logger.info(" All symbolic goals met.")
            return SymbolicPlanResult(
                kind="finish", 
                answer="Analysis complete. All goals satisfied.",
                why="All defined goals in ontology returned True."
            )

        # ---------------------------------------------------------
        # Step B: Generate Candidates (A_valid)
        # ---------------------------------------------------------
        valid_operators = []
        for op in self.operators:
            # For MVP, we use rigid SPARQL preconditions.
            # In future, we might use Workbench focus/gaps here.
            is_feasible = self.belief_base.ask(op.precondition)
            if is_feasible:
                valid_operators.append(op)
        
        if not valid_operators:
             logger.warning(f"No executable operator found. Missing goals: {missing_goals}")
             return SymbolicPlanResult(
                 kind="fail", 
                 answer="I cannot proceed. No valid actions available given current belief state.",
                 why=f"No operator precondition met. Missing goals: {missing_goals}"
             )

        # ---------------------------------------------------------
        # Step C: Heuristic Selection
        # ---------------------------------------------------------
        # Sort by Priority (Desc) then by ID (Asc) for determinism
        valid_operators.sort(key=lambda x: (PRIORITY_MAP.get(x.id, 0), x.id), reverse=True)
        
        selected_op = valid_operators[0]
        
        logger.info(f"Selected '{selected_op.id}' from {len(valid_operators)} candidates.")
        
        return SymbolicPlanResult(
            kind="action",
            selected_operator=selected_op,
            valid_operators=valid_operators,
            why=f"Highest priority ({PRIORITY_MAP.get(selected_op.id, 0)}) among {len(valid_operators)} candidates."
        )
