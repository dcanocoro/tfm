"""
Artifact registry with dynamic section completion conditions.
"""
from __future__ import annotations

from typing import Dict, Optional

from .schema import ArtifactSectionSpec, ArtifactSpec


def _agent_response_section_condition(response_type: str, section_keyword: str) -> str:
    return f"""
        PREFIX fin: <http://fin-agent.org/ontology/>
        PREFIX ex: <http://fin-agent.org/memory/>
        ASK {{
            ?s a ex:Session ; ex:hasAnswer ?a .
            ?a a fin:AgentResponse ;
               fin:answerStatus ?status ;
               fin:responseType ?rtype ;
               fin:answerContent ?content .
            FILTER(STR(?status) = "Delivered")
            FILTER(UCASE(STR(?rtype)) = UCASE("{response_type}"))
            FILTER(
                CONTAINS(LCASE(STR(?content)), LCASE("{section_keyword}"))
                || STRLEN(STR(?content)) > 420
            )
            FILTER(STRLEN(STR(?content)) > 80)
        }}
    """


def _agent_response_condition(response_type: str) -> str:
    return f"""
        PREFIX fin: <http://fin-agent.org/ontology/>
        PREFIX ex: <http://fin-agent.org/memory/>
        ASK {{
            ?s a ex:Session ; ex:hasAnswer ?a .
            ?a a fin:AgentResponse ;
               fin:answerStatus ?status ;
               fin:responseType ?rtype .
            FILTER(STR(?status) = "Delivered")
            FILTER(UCASE(STR(?rtype)) = UCASE("{response_type}"))
        }}
    """


def _agent_response_result_query(response_type: str) -> str:
    return f"""
        PREFIX fin: <http://fin-agent.org/ontology/>
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?content WHERE {{
            ?s a ex:Session ; ex:hasAnswer ?a .
            ?a a fin:AgentResponse ;
               fin:answerStatus ?status ;
               fin:responseType ?rtype ;
               fin:answerContent ?content .
            FILTER(STR(?status) = "Delivered")
            FILTER(UCASE(STR(?rtype)) = UCASE("{response_type}"))
        }} LIMIT 1
    """


def _thesis_section_condition(section_keyword: str) -> str:
    return f"""
        PREFIX fin: <http://fin-agent.org/ontology/>
        PREFIX ex: <http://fin-agent.org/memory/>
        ASK {{
            ?s a ex:Session ; ex:hasThesis ?t .
            ?t a fin:InvestmentThesis ;
               fin:thesisStatus ?status ;
               fin:thesisContent ?content .
            FILTER(STR(?status) = "Finalized")
            FILTER(
                CONTAINS(LCASE(STR(?content)), LCASE("{section_keyword}"))
                || STRLEN(STR(?content)) > 700
            )
            FILTER(STRLEN(STR(?content)) > 120)
        }}
    """


INVESTMENT_THESIS_CONDITION = """
    PREFIX fin: <http://fin-agent.org/ontology/>
    PREFIX ex: <http://fin-agent.org/memory/>
    ASK {
        ?s a ex:Session ; ex:hasThesis ?t .
        ?t a fin:InvestmentThesis ;
           fin:thesisStatus ?status .
        FILTER(STR(?status) = "Finalized")
    }
"""


INVESTMENT_THESIS_RESULT_QUERY = """
    PREFIX fin: <http://fin-agent.org/ontology/>
    PREFIX ex: <http://fin-agent.org/memory/>
    SELECT ?content WHERE {
        ?s a ex:Session ; ex:hasThesis ?t .
        ?t a fin:InvestmentThesis ;
           fin:thesisStatus ?status ;
           fin:thesisContent ?content .
        FILTER(STR(?status) = "Finalized")
    } LIMIT 1
"""


ARTIFACT_SPECS: Dict[str, ArtifactSpec] = {
    "DirectAnswer": ArtifactSpec(
        id="DirectAnswer",
        description="Respuesta directa y concisa.",
        sections=[
            ArtifactSectionSpec(
                id="answer",
                label="Respuesta",
                required=True,
                completion_condition=_agent_response_section_condition("DirectAnswer", "respuesta"),
            )
        ],
        completion_condition=_agent_response_condition("DirectAnswer"),
        result_query=_agent_response_result_query("DirectAnswer"),
        metadata={"max_depth_hint": 2, "response_type": "DirectAnswer", "goal_types": ["AnswerUser", "UpdateProfile"]},
    ),
    "ExecutiveBrief": ArtifactSpec(
        id="ExecutiveBrief",
        description="Resumen ejecutivo con contexto, riesgos y conclusion.",
        sections=[
            ArtifactSectionSpec(id="summary", label="Resumen ejecutivo", required=True, completion_condition=_agent_response_section_condition("Brief", "resumen")),
            ArtifactSectionSpec(id="key_points", label="Puntos clave", required=True, completion_condition=_agent_response_section_condition("Brief", "puntos clave")),
            ArtifactSectionSpec(id="risks", label="Riesgos", required=True, completion_condition=_agent_response_section_condition("Brief", "riesgos")),
            ArtifactSectionSpec(id="outlook", label="Conclusion", required=True, completion_condition=_agent_response_section_condition("Brief", "conclusion")),
        ],
        completion_condition=_agent_response_condition("Brief"),
        result_query=_agent_response_result_query("Brief"),
        metadata={"max_depth_hint": 5, "response_type": "Brief", "goal_types": ["AnswerUser"]},
    ),
    "CompanyOverview": ArtifactSpec(
        id="CompanyOverview",
        description="Overview de compania con negocio, riesgos y catalizadores.",
        sections=[
            ArtifactSectionSpec(id="business", label="Negocio", required=True, completion_condition=_agent_response_section_condition("CompanyOverview", "negocio")),
            ArtifactSectionSpec(id="financials", label="Metricas clave", required=True, completion_condition=_agent_response_section_condition("CompanyOverview", "metricas")),
            ArtifactSectionSpec(id="catalysts", label="Catalizadores", required=True, completion_condition=_agent_response_section_condition("CompanyOverview", "catalizadores")),
            ArtifactSectionSpec(id="risks", label="Riesgos", required=True, completion_condition=_agent_response_section_condition("CompanyOverview", "riesgos")),
        ],
        completion_condition=_agent_response_condition("CompanyOverview"),
        result_query=_agent_response_result_query("CompanyOverview"),
        metadata={"max_depth_hint": 6, "response_type": "CompanyOverview", "goal_types": ["ExplainCompany"]},
    ),
    "ComparisonTable": ArtifactSpec(
        id="ComparisonTable",
        description="Comparacion estructurada entre alternativas.",
        sections=[
            ArtifactSectionSpec(id="criteria", label="Criterios", required=True, completion_condition=_agent_response_section_condition("Comparison", "criterios")),
            ArtifactSectionSpec(id="comparison", label="Comparacion", required=True, completion_condition=_agent_response_section_condition("Comparison", "comparacion")),
            ArtifactSectionSpec(id="tradeoffs", label="Trade-offs", required=True, completion_condition=_agent_response_section_condition("Comparison", "trade-offs")),
            ArtifactSectionSpec(id="recommendation", label="Recomendacion", required=True, completion_condition=_agent_response_section_condition("Comparison", "recomendacion")),
        ],
        completion_condition=_agent_response_condition("Comparison"),
        result_query=_agent_response_result_query("Comparison"),
        metadata={"max_depth_hint": 7, "response_type": "Comparison", "goal_types": ["AnswerUser", "ExplainCompany"]},
    ),
    "Checklist": ArtifactSpec(
        id="Checklist",
        description="Checklist accionable paso a paso.",
        sections=[
            ArtifactSectionSpec(id="objective", label="Objetivo", required=True, completion_condition=_agent_response_section_condition("Checklist", "objetivo")),
            ArtifactSectionSpec(id="steps", label="Pasos", required=True, completion_condition=_agent_response_section_condition("Checklist", "pasos")),
            ArtifactSectionSpec(id="validation", label="Validacion", required=True, completion_condition=_agent_response_section_condition("Checklist", "validacion")),
        ],
        completion_condition=_agent_response_condition("Checklist"),
        result_query=_agent_response_result_query("Checklist"),
        metadata={"max_depth_hint": 4, "response_type": "Checklist", "goal_types": ["AnswerUser"]},
    ),
    "InvestmentThesis": ArtifactSpec(
        id="InvestmentThesis",
        description="Tesis de inversion final con argumentos y soporte.",
        sections=[
            ArtifactSectionSpec(id="thesis", label="Tesis", required=True, completion_condition=_thesis_section_condition("tesis")),
            ArtifactSectionSpec(id="support", label="Soporte", required=True, completion_condition=_thesis_section_condition("soporte")),
            ArtifactSectionSpec(id="risks", label="Riesgos", required=True, completion_condition=_thesis_section_condition("riesgos")),
            ArtifactSectionSpec(id="decision", label="Decision", required=True, completion_condition=_thesis_section_condition("decision")),
        ],
        completion_condition=INVESTMENT_THESIS_CONDITION,
        result_query=INVESTMENT_THESIS_RESULT_QUERY,
        metadata={"max_depth_hint": 12, "response_type": None, "goal_types": ["ThesisGenerated"]},
    ),
}


ARTIFACT_ALIASES = {
    "directanswer": "DirectAnswer",
    "companyoverview": "CompanyOverview",
    "brief": "ExecutiveBrief",
    "executivebrief": "ExecutiveBrief",
    "comparison": "ComparisonTable",
    "comparisontable": "ComparisonTable",
    "checklist": "Checklist",
    "investmentthesis": "InvestmentThesis",
}


DEFAULT_ARTIFACT_BY_GOAL = {
    "AnswerUser": "DirectAnswer",
    "ExplainCompany": "CompanyOverview",
    "ThesisGenerated": "InvestmentThesis",
    "UpdateProfile": "DirectAnswer",
}


def resolve_artifact_spec(goal_id: Optional[str], requested_artifact: Optional[str]) -> ArtifactSpec:
    if requested_artifact:
        candidate = ARTIFACT_ALIASES.get(requested_artifact.strip().lower(), requested_artifact.strip())
        spec = ARTIFACT_SPECS.get(candidate)
        if spec:
            return spec

    by_goal = ARTIFACT_SPECS.get(DEFAULT_ARTIFACT_BY_GOAL.get(goal_id or "", ""))
    if by_goal:
        return by_goal

    return ARTIFACT_SPECS["DirectAnswer"]
