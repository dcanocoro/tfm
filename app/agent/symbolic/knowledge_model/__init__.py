"""
Módulo de Conocimiento Simbólico.
Exporta esquemas, operadores, objetivos y utilidades de mapeo de intenciones para el motor de razonamiento.
"""

from .goals import GOAL_SPECS
from .operators import DELIBERATIVE_OPERATORS
from .schema import (
    CrossReferenceRule,
    EpistemicEffectSpec,
    EpistemicPrecondition,
    GoalActivation,
    GoalSpec,
    GraphTemplate,
    InputBinding,
    LiftingRule,
    OperatorSpec,
)

__all__ = [
    "CrossReferenceRule",
    "DELIBERATIVE_OPERATORS",
    "EpistemicEffectSpec",
    "EpistemicPrecondition",
    "GOAL_SPECS",
    "GoalActivation",
    "GoalSpec",
    "GraphTemplate",
    "InputBinding",
    "LiftingRule",
    "OperatorSpec",
]
