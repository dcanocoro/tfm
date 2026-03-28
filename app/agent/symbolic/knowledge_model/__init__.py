"""
Módulo de Conocimiento Simbólico.
Exporta esquemas, operadores, objetivos y utilidades de mapeo de intenciones para el motor de razonamiento.
"""

from .goals import GOAL_SPECS
from .artifacts import ARTIFACT_SPECS
from .operators import DELIBERATIVE_OPERATORS, OPERATORS
from .schema import (
    ArtifactSectionSpec,
    ArtifactSpec,
    ControlFact,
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

def resolve_artifact_spec(goal_type: str | None, artifact_type: str | None) -> ArtifactSpec:
    """
    Resuelve el ArtifactSpec adecuado dado un goal_type o un artifact_type explícito.
    """
    if artifact_type and artifact_type in ARTIFACT_SPECS:
        return ARTIFACT_SPECS[artifact_type]
    
    # Fallback a WebGroundedAnswer si existe, o el primero disponible
    if "WebGroundedAnswer" in ARTIFACT_SPECS:
        return ARTIFACT_SPECS["WebGroundedAnswer"]
        
    if ARTIFACT_SPECS:
        return next(iter(ARTIFACT_SPECS.values()))
        
    raise ValueError(f"No artifact specs defined. Cannot resolve for type={artifact_type}")

__all__ = [
    "ARTIFACT_SPECS",
    "ArtifactSectionSpec",
    "ArtifactSpec",
    "ControlFact",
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
    "OPERATORS",
    "OperatorSpec",
    "resolve_artifact_spec",
]
