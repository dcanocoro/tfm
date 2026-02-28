"""
Módulo de Conocimiento Simbólico.
Exporta esquemas, operadores, objetivos y utilidades de mapeo de intenciones para el motor de razonamiento.
"""

from .goals import (
    ANSWER_STATUS_DELIVERED,
    ANSWER_STATUS_DRAFT,
    DEFAULT_GOAL_ID,
    GOALS,
    GOAL_SPECS,
    RESPONSE_TYPE_BRIEF,
    RESPONSE_TYPE_CHECKLIST,
    RESPONSE_TYPE_COMPARISON,
    RESPONSE_TYPE_COMPANY_OVERVIEW,
    RESPONSE_TYPE_DIRECT_ANSWER,
)
from .intent_mapping import map_intent_to_goal
from .operators import OPERATORS
from .schema import CrossReferenceRule, GoalSpec, GraphTemplate, InputBinding, LiftingRule, OperatorSpec

__all__ = [
    "ANSWER_STATUS_DELIVERED",
    "ANSWER_STATUS_DRAFT",
    "CrossReferenceRule",
    "DEFAULT_GOAL_ID",
    "GOALS",
    "GOAL_SPECS",
    "GoalSpec",
    "GraphTemplate",
    "InputBinding",
    "LiftingRule",
    "OPERATORS",
    "OperatorSpec",
    "RESPONSE_TYPE_BRIEF",
    "RESPONSE_TYPE_CHECKLIST",
    "RESPONSE_TYPE_COMPARISON",
    "RESPONSE_TYPE_COMPANY_OVERVIEW",
    "RESPONSE_TYPE_DIRECT_ANSWER",
    "map_intent_to_goal",
]
