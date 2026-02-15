from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any
import logging

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.ontology import GOALS, OPERATORS

logger = logging.getLogger(__name__)

@dataclass
class OperatorSpec:
    id: str
    name: str
    precondition: str # SPARQL ASK
    argument_query: str # SPARQL SELECT
    tool_name: str
    input_spec: Dict[str, Any] # Binding strategies
    output_spec: Dict[str, Any] # Normalization & Lifting rules

class SymbolicPlanResult:
    """Distinct from the LLM-based PlanStep."""
    def __init__(self, kind: str, operator: Optional[OperatorSpec] = None, answer: Optional[str] = None):
        self.kind = kind # "action", "finish", "fail"
        self.operator = operator
        self.answer = answer

class SymbolicPlanner:
    """
    Component 2.1: The Greedy Symbolic Planner.
    Iterates through a fixed priority list of operators.
    No backtracking. No search tree.
    """
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base
        self.operators = [OperatorSpec(**op) for op in OPERATORS]
        self.goals = GOALS

    def plan(self) -> SymbolicPlanResult:
        """
        1. Check if Goals are met.
        2. If not, find the first executable operator.
        """
        # 1. Check Success (All goals met?)
        all_goals_met = True
        for goal in self.goals:
            is_met = self.belief_base.ask(goal["condition"])
            if not is_met:
                all_goals_met = False
                logger.info(f"Goal '{goal['id']}' not met yet.")
                break # Greedy: Stop at first unmet goal? Or check all? 
                      # For v0 let's assume one main goal usually.
        
        if all_goals_met:
            logger.info("All symbolic goals met.")
            return SymbolicPlanResult(kind="finish", answer="Analysis complete based on investment thesis.")

        # 2. Find Operator
        for op in self.operators:
            # Check Precondition
            is_feasible = self.belief_base.ask(op.precondition)
            if is_feasible:
                logger.info(f"Operator '{op.id}' selected (Precondition met).")
                return SymbolicPlanResult(kind="action", operator=op)
            else:
                logger.debug(f"Operator '{op.id}' skipped (Precondition false).")

        # 3. No Op found
        logger.warning("No executable operator found. Planner stuck.")
        return SymbolicPlanResult(kind="fail", answer="I cannot proceed. Missing prerequisites for all actions.")
