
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
        condition=_ANSWER_DELIVERED_CONDITION,
        intent_types=["AnswerUser", "GeneralQuery", "GeneralQuestion"],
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
    ),
    "ThesisGenerated": GoalSpec(
        id="ThesisGenerated",
        description="Existe una tesis de inversion finalizada en la sesion actual.",
        condition=_THESIS_GENERATED_CONDITION,
        intent_types=["GenerateThesis", "FullAnalysis"],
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
    ),
    "ExplainCompany": GoalSpec(
        id="ExplainCompany",
        description="Disponer de datos suficientes para explicar una empresa concreta.",
        condition=_COMPANY_OVERVIEW_DELIVERED_CONDITION,
        intent_types=["ExplainTicker", "CompanyQuery", "ExplainCompany", "CompanyOverview"],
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
    ),
    "UpdateProfile": GoalSpec(
        id="UpdateProfile",
        description="Actualizar o crear el perfil de inversor de la sesion.",
        condition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ;
                   ex:hasProfile ?p .
                ?p a fin:InvestorProfile .
            }
        """,
        intent_types=["UpdateProfile", "AdjustRisk"],
        operator_bias=["ExtractInvestorProfile", "FormulateStrategy", "AskClarifyingQuestion"],
    ),
    "ProfileReady": GoalSpec(
        id="ProfileReady",
        description="Existe InvestorProfile para la sesion.",
        condition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:hasProfile ?p .
                ?p a fin:InvestorProfile .
            }
        """,
        operator_bias=["ExtractInvestorProfile", "AskClarifyingQuestion"],
    ),
    "StrategyReady": GoalSpec(
        id="StrategyReady",
        description="Existe QuantitativeStrategy para la sesion.",
        condition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:hasStrategy ?st .
                ?st a fin:QuantitativeStrategy .
            }
        """,
        operator_bias=["FormulateStrategy", "AskClarifyingQuestion"],
    ),
    "UniverseReady": GoalSpec(
        id="UniverseReady",
        description="WorkingSet con al menos una empresa.",
        condition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                ?c a fin:Company .
            }
        """,
        operator_bias=["BuildUniverse", "ResolveFocusEntity", "AskClarifyingQuestion"],
    ),
    "EnrichmentReady": GoalSpec(
        id="EnrichmentReady",
        description="Existe al menos una metrica o noticia sobre empresas del WorkingSet.",
        condition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                {
                    ?m a fin:MarketMetric ; fin:aboutEntity ?c .
                } UNION {
                    ?n a fin:NewsItem ; fin:aboutEntity ?c .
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
