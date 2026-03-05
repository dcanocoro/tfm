"""
Declarative user-intent goals. No subgoals, no operator bias.
"""
from __future__ import annotations

from typing import Dict

from .schema import GoalSpec


ANSWER_STATUS_DRAFT = "Draft"
ANSWER_STATUS_DELIVERED = "Delivered"

RESPONSE_TYPE_DIRECT_ANSWER = "DirectAnswer"
RESPONSE_TYPE_COMPANY_OVERVIEW = "CompanyOverview"
RESPONSE_TYPE_BRIEF = "Brief"
RESPONSE_TYPE_COMPARISON = "Comparison"
RESPONSE_TYPE_CHECKLIST = "Checklist"

GOAL_SPECS: Dict[str, GoalSpec] = {
    "AnswerUser": GoalSpec(
        id="AnswerUser",
        description="Responder al usuario con un artefacto final entregable.",
        artifact_id="DirectAnswer",
        metadata={"intent_types": ["AnswerUser", "GeneralQuery", "GeneralQuestion"]},
    ),
    "ThesisGenerated": GoalSpec(
        id="ThesisGenerated",
        description="Generar una tesis de inversion final.",
        artifact_id="InvestmentThesis",
        metadata={"intent_types": ["GenerateThesis", "FullAnalysis"]},
    ),
    "ExplainCompany": GoalSpec(
        id="ExplainCompany",
        description="Explicar una empresa concreta con evidencia reciente.",
        artifact_id="CompanyOverview",
        metadata={"intent_types": ["ExplainTicker", "CompanyQuery", "ExplainCompany", "CompanyOverview"]},
    ),
    "UpdateProfile": GoalSpec(
        id="UpdateProfile",
        description="Actualizar el perfil de inversor segun la ultima preferencia del usuario.",
        artifact_id="DirectAnswer",
        metadata={"intent_types": ["UpdateProfile", "AdjustRisk"]},
    ),
}

DEFAULT_GOAL_ID = "AnswerUser"

# Legacy compatibility fallback (deprecated).
GOALS = [
    {
        "id": "ThesisGenerated",
        "description": "Generar una tesis de inversion final.",
        "condition": "",
    }
]
