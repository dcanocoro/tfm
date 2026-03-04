
"""
Definición de Objetivos (Goals) y sus condiciones de satisfacción (SPARQL).
Determinan cuándo el agente ha completado una tarea o necesita planificación.
"""
from __future__ import annotations
from typing import Dict
from .schema import GoalSpec


_THESIS_GENERATED_CONDITION = """
    PREFIX fin: <http://fin-agent.org/ontology/>
    PREFIX ex: <http://fin-agent.org/memory/>
    ASK {
        ?s a ex:Session .
        ?s ex:hasThesis ?t .
        ?t a fin:InvestmentThesis .
        ?t fin:thesisStatus ?status .
        FILTER(STR(?status) = "Finalized")
    }
"""

_ANSWER_DELIVERED_CONDITION = """
    PREFIX fin: <http://fin-agent.org/ontology/>
    PREFIX ex: <http://fin-agent.org/memory/>
    ASK {
        ?s a ex:Session ;
           ex:hasAnswer ?a .
        ?a a fin:AgentResponse ;
           fin:answerStatus ?status .
        FILTER(STR(?status) = "Delivered")
    }
"""

_COMPANY_OVERVIEW_DELIVERED_CONDITION = """
    PREFIX fin: <http://fin-agent.org/ontology/>
    PREFIX ex: <http://fin-agent.org/memory/>
    ASK {
        ?s a ex:Session ;
           ex:hasAnswer ?a .
        ?a a fin:AgentResponse ;
           fin:answerStatus ?status ;
           fin:responseType ?responseType .
        FILTER(STR(?status) = "Delivered")
        FILTER(STR(?responseType) = "CompanyOverview")
    }
"""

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
        description="Producir una respuesta final entregada al usuario.",
        artifact_id="DirectAnswer",
        condition=_ANSWER_DELIVERED_CONDITION,
        operator_bias=[
            "ResearchTopic",
            "AnswerDirectly",
            "WebSearchGeneral",
            "DeepResearchTopic",
            "Synthesize",
            "StructureResponse",
            "FinalizeAnswer",
            "AskClarifyingQuestion",
        ],
        metadata={"intent_types": ["AnswerUser", "GeneralQuery", "GeneralQuestion"]},
    ),
    "ThesisGenerated": GoalSpec(
        id="ThesisGenerated",
        description="Existe una tesis de inversion finalizada en la sesion actual.",
        artifact_id="InvestmentThesis",
        condition=_THESIS_GENERATED_CONDITION,
        operator_bias=[
            "ExtractInvestorProfile",
            "FormulateStrategy",
            "BuildUniverse",
            "WebSearchCompany",
            "AnalyzeUniverse",
            "GenerateThesis",
            "AskClarifyingQuestion",
        ],
        subgoals=["ProfileReady", "StrategyReady", "UniverseReady", "EnrichmentReady"],
        metadata={"intent_types": ["GenerateThesis", "FullAnalysis"]},
    ),
    "ExplainCompany": GoalSpec(
        id="ExplainCompany",
        description="Disponer de datos suficientes para explicar una empresa concreta.",
        artifact_id="CompanyOverview",
        condition=_COMPANY_OVERVIEW_DELIVERED_CONDITION,
        operator_bias=[
            "ResolveFocusEntity",
            "WebSearchCompany",
            "AnalyzeUniverse",
            "AnswerDirectly",
            "Synthesize",
            "StructureResponse",
            "FinalizeAnswer",
            "AskClarifyingQuestion",
        ],
        metadata={"intent_types": ["ExplainTicker", "CompanyQuery", "ExplainCompany", "CompanyOverview"]},
    ),
    "UpdateProfile": GoalSpec(
        id="UpdateProfile",
        description="Actualizar o crear el perfil de inversor de la sesion.",
        condition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx ex:profileReady ?profile_ready_state .
            }
        """,
        operator_bias=["ExtractInvestorProfile", "FormulateStrategy", "AskClarifyingQuestion"],
        metadata={"intent_types": ["UpdateProfile", "AdjustRisk"]},
    ),
    "ProfileReady": GoalSpec(
        id="ProfileReady",
        description="Existe InvestorProfile para la sesion.",
        condition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx ex:profileReady ?profile_ready_state .
            }
        """,
        operator_bias=["ExtractInvestorProfile", "AskClarifyingQuestion"],
    ),
    "StrategyReady": GoalSpec(
        id="StrategyReady",
        description="Existe QuantitativeStrategy para la sesion.",
        condition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx ex:strategyReady ?strategy_ready_state .
            }
        """,
        operator_bias=["FormulateStrategy", "AskClarifyingQuestion"],
    ),
    "UniverseReady": GoalSpec(
        id="UniverseReady",
        description="WorkingSet con al menos una empresa.",
        condition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx ex:universePopulated ?universe_populated_state .
            }
        """,
        operator_bias=["BuildUniverse", "ResolveFocusEntity", "AskClarifyingQuestion"],
    ),
    "EnrichmentReady": GoalSpec(
        id="EnrichmentReady",
        description="Existe al menos una metrica o noticia sobre empresas del WorkingSet.",
        condition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                {
                    ?ctx ex:companySearchReady ?company_search_state .
                }
                UNION
                {
                    ?ctx ex:metricsReady ?metrics_ready_state .
                }
            }
        """,
        operator_bias=["WebSearchCompany", "AnalyzeUniverse", "AskClarifyingQuestion"],
    ),
}

DEFAULT_GOAL_ID = "AnswerUser"

# Legacy GOALS maintained as fallback (deprecated).
GOALS = [
    {
        "id": "ThesisGenerated",
        "description": "Existe una tesis de inversion finalizada en la sesion actual.",
        "condition": _THESIS_GENERATED_CONDITION,
    }
]
