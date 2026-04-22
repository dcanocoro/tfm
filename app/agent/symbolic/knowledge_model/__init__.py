"""
Módulo de Conocimiento Simbólico.
Exporta esquemas, operadores, objetivos y utilidades de mapeo de intenciones para el motor de razonamiento.
"""

from .operators import DELIBERATIVE_OPERATORS
from .schema import (
    EpistemicEffectSpec,
    EpistemicPrecondition,
    GraphTemplate,
    InputBinding,
    OperatorSpec,
)

__all__ = [
    "DELIBERATIVE_OPERATORS",
    "EpistemicEffectSpec",
    "EpistemicPrecondition",
    "GraphTemplate",
    "InputBinding",
    "OperatorSpec",
]
