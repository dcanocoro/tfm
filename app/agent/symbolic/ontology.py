import re
from typing import List, Dict, Optional, Any, Tuple
from pydantic import BaseModel, Field
from rdflib import Namespace

# ==========================================
# 1. DEFINICIÓN DE ESTRUCTURAS (Schema)
# ==========================================

class InputBinding(BaseModel):
    """Regla para extraer un argumento del Grafo y pasarlo a la Herramienta."""
    query_variable: str       # Variable en la query SPARQL (ej. "?ticker")
    arg_name: str             # Nombre del argumento en la función Python (ej. "symbol")
    strategy: str = "FIRST"   # FIRST, ALL, UNIQUE, COALESCE

class LiftingRule(BaseModel):
    """Regla para mapear un campo del JSON de salida a una propiedad RDF."""
    json_path: str            # Clave en el dict de salida (ej. "price")
    ontology_predicate: str   # Predicado RDF (ej. "fin:metricValue")
    data_type: str = "string" # decimal, integer, datetime, boolean, string

    # --- Semantic Lifting v2 ---
    value_kind: str = "literal"      # "literal" | "entity_ref"
    entity_class: Optional[str] = None  # RDF class for entity_ref (ej. "fin:SectorIndustry")

class CrossReferenceRule(BaseModel):
    """
    Regla declarativa para vincular una entidad nueva a una entidad existente en el grafo.

    Ejemplo: al crear fin:MarketMetric con fin:ticker = "AAPL", busca la
    fin:Company cuyo fin:ticker = "AAPL" y añade el triple fin:aboutEntity.

    Fields
    ------
    source_predicate : predicado de la NUEVA entidad cuyo valor se usa como clave de
                       búsqueda (ej. "fin:ticker").  Debe coincidir con el
                       ontology_predicate de algún LiftingRule del mismo GraphTemplate.
    lookup_class     : rdf:type de la entidad EXISTENTE a buscar (ej. "fin:Company").
    lookup_predicate : predicado para comparar en la entidad existente (ej. "fin:ticker").
    link_predicate   : predicado del triple nuevo:
                           nueva_entidad --link_predicate--> entidad_existente
                       (ej. "fin:aboutEntity").
    target_graph     : grafo en el que buscar ("world", "union", "workbench").
    """
    source_predicate: str
    lookup_class: str
    lookup_predicate: str
    link_predicate: str
    target_graph: str = "world"

class GraphTemplate(BaseModel):
    """Plantilla para construir el subgrafo de salida."""
    root_class: str           # Clase RDF del nodo principal (ej. "fin:Company")
    attributes: List[LiftingRule] = []
    # Para estructuras anidadas (ej. Noticia -> Claims)
    nested_objects: Dict[str, 'GraphTemplate'] = {}
    parent_relation_predicate: Optional[str] = None  # Cómo se une el anidado al padre

    # ------------------------------------------------------------------
    # Campos declarativos del Módulo de Semantic Lifting
    # ------------------------------------------------------------------

    id_fields: List[str] = ["id", "symbol", "ticker"]
    """Campos del JSON de salida usados para construir una URI estable, en orden de preferencia."""

    session_link_predicate: Optional[str] = None
    """Si se especifica, añade: session --session_link_predicate--> entidad.
    Ejemplo: "ex:hasProfile", "ex:hasStrategy", "ex:hasThesis"."""

    workingset_link: bool = False
    """Si True, vincula esta entidad al WorkingSet activo mediante fin:includes."""

    cross_references: List[CrossReferenceRule] = []
    """Reglas para vincular esta entidad a entidades preexistentes en el grafo."""

    # --- Semantic Lifting v2: Validation & Robustness ---
    required_fields: List[str] = []
    """Dot-notation paths (e.g. 'evidence.source.url') that must exist for data to be valid."""

    min_confidence: Optional[float] = None
    """Minimum confidence threshold. Items below this go to staging/workbench."""

    id_strategy: str = "run"
    """'run' = URI includes run_id (current). 'stable' = URI without run_id for dedup."""

    auto_provenance: bool = True
    """If True, adds fin:createdAt, fin:confidence, fin:isSynthetic automatically."""

class OperatorSpec(BaseModel):
    """Especificación completa de una Acción del Agente."""
    id: str
    description: str
    tool_name: str            # Nombre de la función en el ToolRegistry

    # Lógica Simbólica
    precondition: str         # SPARQL ASK: ¿Puedo ejecutar esto ahora?
    argument_query: str       # SPARQL SELECT: ¿Qué datos necesito?

    # Mapeo
    inputs: List[InputBinding]
    output_template: GraphTemplate

    # --- Semantic Lifting v2: Extraction & Merge Policy ---
    extraction_mode: str = "none"
    """'none' = JSON parse only. 'llm' = always LLM extract. 'hybrid' = try JSON first, LLM fallback."""

    output_schema: Optional[Dict[str, Any]] = None
    """Simplified JSON Schema describing the expected canonical output structure."""

    merge_policy: str = "world"
    """Target graph for successful merge: 'world' | 'workbench' | 'staging' (staging maps to workbench)."""

    staging_on_fail: bool = True
    """If True, failed validation/extraction sends data to workbench instead of aborting."""

class GoalSpec(BaseModel):
    """Declarative goal specification for goal-driven planning."""
    id: str
    description: str
    condition: str
    intent_types: List[str] = Field(default_factory=list)
    operator_bias: List[str] = Field(default_factory=list)
    subgoals: List[str] = Field(default_factory=list)
    condition_template: Optional[str] = None

# ==========================================
# 2. NAMESPACES & CONSTANTS
# ==========================================

from .namespaces import FIN, EX, USER

# ==========================================
# 3. GOALS (Teleología)
# ==========================================
# Definen cuándo el agente ha terminado su trabajo.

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
            "AnswerDirectly",
            "WebSearchGeneral",
            "Synthesize",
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
            "Synthesize",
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

def map_intent_to_goal(intent: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """Maps extracted intent to a GoalSpec id + params."""
    intent = intent or {}
    raw_intent_type = intent.get("intent_type") or DEFAULT_GOAL_ID
    intent_type = str(raw_intent_type)
    normalized_intent_type = re.sub(r"[\s_-]+", "", intent_type).lower()
    params: Dict[str, Any] = {}

    if intent.get("ticker"):
        params["ticker"] = str(intent["ticker"]).upper()
    elif intent.get("symbol"):
        params["ticker"] = str(intent["symbol"]).upper()
    elif intent.get("summary"):
        match = re.search(r"\b[A-Z]{1,5}\b", str(intent["summary"]))
        if match:
            params["ticker"] = match.group(0).upper()

    alias_map = {
        "thesisgenerated": "ThesisGenerated",
        "generatethesis": "ThesisGenerated",
        "fullanalysis": "ThesisGenerated",
        "explainticker": "ExplainCompany",
        "companyquery": "ExplainCompany",
        "explaincompany": "ExplainCompany",
        "companyoverview": "ExplainCompany",
        "updateprofile": "UpdateProfile",
        "adjustrisk": "UpdateProfile",
        "answeruser": "AnswerUser",
        "generalquery": "AnswerUser",
        "generalquestion": "AnswerUser",
    }
    mapped_goal = alias_map.get(normalized_intent_type)
    if mapped_goal:
        return mapped_goal, params

    for goal_id, spec in GOAL_SPECS.items():
        normalized_aliases = {
            re.sub(r"[\s_-]+", "", str(alias)).lower()
            for alias in spec.intent_types
        }
        if normalized_intent_type in normalized_aliases:
            return goal_id, params

    return DEFAULT_GOAL_ID, params

# ==========================================
# 4. OPERATORS (Espacio de Acciones)
# ==========================================
#
# Grafo de dependencias (blackboard):
#
#   OP1 → OP2 → OP3 ─┬─→ OP4 (news)  ⚡ ──┬──→ OP6 (tesis)
#                      │                     │
#                      └─→ OP5 (metrics) ⚡ ─┘
#
# OP4 y OP5 son independientes entre sí (ambos feasible tras OP3).
# OP6 se desbloquea cuando al menos UNO de OP4/OP5 ha producido datos.
# El PRIORITY_MAP del planner resuelve el orden cuando varios son feasible.
#

OPERATORS = [
    # ---------------------------------------------------------
    # OP 1: Grounding / Entender al Usuario
    # ---------------------------------------------------------
    # Lee:   lastUserMessage
    # Escribe: fin:InvestorProfile → sesión
    # ---------------------------------------------------------
    OperatorSpec(
        id="ExtractInvestorProfile",
        description="Extrae el perfil de inversor del texto del usuario.",
        tool_name="parse_investor_profile",

        # Precondición: Hay mensaje del usuario Y no hay perfil en la sesión.
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:lastUserMessage ?msg .
                FILTER NOT EXISTS { ?s ex:hasProfile ?p }
            }
        """,

        # Args: texto crudo del usuario
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?msg WHERE { ?s a ex:Session ; ex:lastUserMessage ?msg . }
        """,
        inputs=[
            InputBinding(query_variable="msg", arg_name="user_text", strategy="FIRST")
        ],

        # Lifting: crear InvestorProfile anclado a la sesión
        output_template=GraphTemplate(
            root_class="fin:InvestorProfile",
            session_link_predicate="ex:hasProfile",
            attributes=[
                LiftingRule(json_path="risk_level", ontology_predicate="fin:riskLevel"),
                LiftingRule(json_path="time_horizon_years", ontology_predicate="fin:timeHorizon", data_type="integer"),
                LiftingRule(json_path="liquidity_needs", ontology_predicate="fin:liquidityNeeds"),
                LiftingRule(json_path="experience_level", ontology_predicate="fin:experienceLevel")
            ]
        )
    ),

    # ---------------------------------------------------------
    # OP 2: Planificación / Estrategia
    # ---------------------------------------------------------
    # Lee:   fin:InvestorProfile (riesgo, horizonte, liquidez)
    # Escribe: fin:QuantitativeStrategy → sesión
    # ---------------------------------------------------------
    OperatorSpec(
        id="FormulateStrategy",
        description="Traduce el perfil abstracto en reglas numéricas de filtrado.",
        tool_name="create_quant_strategy",

        # Precondición DEFENSIVA: hay perfil Y (no hay estrategia O la estrategia
        # existente carece de parámetros clave — caso de fallback/defaults vacíos).
        # Esto captura el caso donde create_quant_strategy devolvió defaults
        # por un fallo de parsing (sector=null, rationale con "Failed to parse").
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasProfile ?p .
                FILTER NOT EXISTS {
                    ?s ex:hasStrategy ?st .
                    ?st fin:targetMaxPE ?pe .
                    ?st fin:targetMinCap ?cap .
                }
            }
        """,

        # Args: atributos del perfil como JSON sintético
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?profile_json WHERE {
                ?s ex:hasProfile ?p .
                OPTIONAL { ?p fin:riskLevel ?risk }
                OPTIONAL { ?p fin:timeHorizon ?horizon }
                OPTIONAL { ?p fin:liquidityNeeds ?liq }
                BIND(CONCAT(
                    '{"risk_level": "', COALESCE(?risk, "medium"), '", ',
                    '"time_horizon_years": ', COALESCE(STR(?horizon), "5"), ', ',
                    '"liquidity_needs": "', COALESCE(?liq, "medium"), '"}'
                ) as ?profile_json)
            }
        """,
        inputs=[
            InputBinding(query_variable="profile_json", arg_name="profile_json")
        ],

        # Lifting: crear QuantitativeStrategy anclada a la sesión
        output_template=GraphTemplate(
            root_class="fin:QuantitativeStrategy",
            session_link_predicate="ex:hasStrategy",
            attributes=[
                LiftingRule(json_path="max_pe", ontology_predicate="fin:targetMaxPE", data_type="decimal"),
                LiftingRule(json_path="min_market_cap", ontology_predicate="fin:targetMinCap", data_type="integer"),
                LiftingRule(json_path="sector", ontology_predicate="fin:targetSector"),
                LiftingRule(json_path="rationale", ontology_predicate="fin:rationale")
            ]
        )
    ),

    # ---------------------------------------------------------
    # OP 3: Percepción / Screening (Build Universe)
    # ---------------------------------------------------------
    # Lee:   fin:QuantitativeStrategy (PE, Cap, Sector)
    # Escribe: fin:Company → WorkingSet
    # ---------------------------------------------------------
    OperatorSpec(
        id="BuildUniverse",
        description="Busca empresas que cumplan la estrategia.",
        tool_name="screen_companies",

        # Precondición: hay estrategia Y el WorkingSet está vacío.
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasStrategy ?st .
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx a fin:DeliberativeContext .
                FILTER NOT EXISTS { ?ctx fin:workingSet ?ws . ?ws fin:includes ?c . }
            }
        """,

        # Args: límites de la estrategia
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?pe ?cap ?sec (3 AS ?limit) WHERE {
                ?s ex:hasStrategy ?st .
                ?s ex:hasDeliberativeContext ?ctx .
                OPTIONAL { ?st fin:targetMaxPE ?pe }
                OPTIONAL { ?st fin:targetMinCap ?cap }
                OPTIONAL { ?st fin:targetSector ?sec }
            }
        """,
        inputs=[
            InputBinding(query_variable="pe", arg_name="max_pe"),
            InputBinding(query_variable="cap", arg_name="min_market_cap"),
            InputBinding(query_variable="sec", arg_name="sector"),
            InputBinding(query_variable="limit", arg_name="limit", strategy="FIRST")
        ],

        output_template=GraphTemplate(
            root_class="fin:Company",
            id_strategy="stable",
            workingset_link=True,
            attributes=[
                LiftingRule(json_path="symbol", ontology_predicate="fin:ticker"),
                LiftingRule(json_path="sector", ontology_predicate="fin:inSector",
                            value_kind="entity_ref", entity_class="fin:SectorIndustry"),
                LiftingRule(json_path="description", ontology_predicate="rdfs:comment")
            ]
        )
    ),

    # ---------------------------------------------------------
    # OP 4: Web Intelligence (Búsqueda Externa)              ⚡
    # ---------------------------------------------------------
    # PARALELO con OP5: ambos se desbloquean tras OP3.
    # No depende de OP5 ni viceversa.
    #
    # Lee:   fin:Company del WorkingSet (sin NewsItem)
    # Escribe: fin:NewsItem → vinculado a Company
    # ---------------------------------------------------------
    OperatorSpec(
        id="WebSearchCompany",
        description="Busca noticias recientes de la empresa usando Tavily y las guarda en el grafo.",
        tool_name="web_search_company",

        extraction_mode="none",
        staging_on_fail=True,

        # Precondición: hay empresa en WS sin noticias vinculadas.
        # Independiente de la existencia de métricas (OP5).
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                ?c a fin:Company ; fin:ticker ?ticker .
                FILTER NOT EXISTS { ?news fin:aboutEntity ?c ; a fin:NewsItem }
            }
        """,

        # Args: ticker de UNA empresa sin noticias
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?ticker ?company_name WHERE {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                ?c a fin:Company ; fin:ticker ?ticker .
                OPTIONAL { ?c fin:companyName ?company_name }
                FILTER NOT EXISTS { ?news fin:aboutEntity ?c ; a fin:NewsItem }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="ticker", arg_name="ticker", strategy="FIRST"),
            InputBinding(query_variable="company_name", arg_name="company_name", strategy="COALESCE")
        ],

        output_template=GraphTemplate(
            root_class="fin:NewsItem",
            id_fields=["url"],
            id_strategy="stable",
            cross_references=[
                CrossReferenceRule(
                    source_predicate="fin:ticker",
                    lookup_class="fin:Company",
                    lookup_predicate="fin:ticker",
                    link_predicate="fin:aboutEntity"
                )
            ],
            attributes=[
                LiftingRule(json_path="title", ontology_predicate="rdfs:label"),
                LiftingRule(json_path="url", ontology_predicate="fin:sourceUrl"),
                LiftingRule(json_path="content", ontology_predicate="rdfs:comment"),
                LiftingRule(json_path="score", ontology_predicate="fin:confidence", data_type="decimal"),
                LiftingRule(json_path="ticker", ontology_predicate="fin:ticker")
            ]
        )
    ),

    # ---------------------------------------------------------
    # OP 5: Análisis / Métricas (Populate Data)               ⚡
    # ---------------------------------------------------------
    # PARALELO con OP4: ambos se desbloquean tras OP3.
    # No depende de OP4 ni viceversa.
    #
    # Lee:   todos los fin:Company del WorkingSet
    # Escribe: fin:MarketMetric → vinculado a Company
    # ---------------------------------------------------------
    OperatorSpec(
        id="AnalyzeUniverse",
        description="Calcula métricas detalladas para el universo seleccionado.",
        tool_name="analyze_universe_metrics",

        # Precondición: hay empresas en WS sin métricas vinculadas.
        # Independiente de la existencia de noticias (OP4).
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                FILTER NOT EXISTS { ?obs fin:aboutEntity ?c ; a fin:MarketMetric }
            }
        """,

        # Args: TODOS los tickers del WorkingSet
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?ticker WHERE {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                ?c fin:ticker ?ticker .
            }
        """,
        inputs=[
            InputBinding(query_variable="ticker", arg_name="tickers", strategy="ALL")
        ],

        output_template=GraphTemplate(
            root_class="fin:MarketMetric",
            id_fields=["symbol", "metric_name"],
            cross_references=[
                CrossReferenceRule(
                    source_predicate="fin:ticker",
                    lookup_class="fin:Company",
                    lookup_predicate="fin:ticker",
                    link_predicate="fin:aboutEntity"
                )
            ],
            attributes=[
                LiftingRule(json_path="metric_name", ontology_predicate="fin:observedMetric"),
                LiftingRule(json_path="value", ontology_predicate="fin:metricValue", data_type="decimal"),
                LiftingRule(json_path="symbol", ontology_predicate="fin:ticker")
            ]
        )
    ),

    # ---------------------------------------------------------
    # OP 6: Articulación / Tesis Final                        🔓
    # ---------------------------------------------------------
    # RELAJADA: no exige métricas obligatoriamente.
    # Basta con que haya Companies en el WS y al menos algún
    # dato de enriquecimiento (métricas O noticias).
    # Esto permite generar tesis incluso si la web search o el
    # cálculo de métricas fallan parcialmente.
    #
    # Lee:   contexto completo materializado (perfil, estrategia,
    #        empresas, métricas, noticias) — lo que haya disponible.
    # Escribe: fin:InvestmentThesis con status "Finalized" → sesión
    # ---------------------------------------------------------
    OperatorSpec(
        id="ResolveFocusEntity",
        description="Crea o asegura una empresa focal en el WorkingSet para el ticker del goal activo.",
        tool_name="resolve_focus_entity",
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g ;
                     fin:workingSet ?ws .
                ?g fin:goalType ?goalType ;
                   fin:goalState ?state ;
                   ex:focusTicker ?ticker .
                FILTER(STR(?goalType) = "ExplainCompany")
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                FILTER NOT EXISTS {
                    ?ws fin:includes ?c .
                    ?c a fin:Company ; fin:ticker ?existingTicker .
                    FILTER(UCASE(STR(?existingTicker)) = UCASE(STR(?ticker)))
                }
            }
        """,
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?ticker WHERE {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalType ?goalType ;
                   fin:goalState ?state ;
                   ex:focusTicker ?ticker .
                FILTER(STR(?goalType) = "ExplainCompany")
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="ticker", arg_name="ticker", strategy="FIRST"),
        ],
        output_template=GraphTemplate(
            root_class="fin:Company",
            id_strategy="stable",
            workingset_link=True,
            attributes=[
                LiftingRule(json_path="symbol", ontology_predicate="fin:ticker"),
                LiftingRule(json_path="company_name", ontology_predicate="fin:companyName"),
                LiftingRule(json_path="sector", ontology_predicate="fin:inSector", value_kind="entity_ref", entity_class="fin:SectorIndustry"),
                LiftingRule(json_path="description", ontology_predicate="rdfs:comment"),
            ]
        )
    ),

    OperatorSpec(
        id="AnswerDirectly",
        description="Genera un borrador de respuesta directa usando el mensaje del usuario.",
        tool_name="answer_directly",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
                ?s a ex:Session ; ex:lastUserMessage ?msg ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                FILTER NOT EXISTS {
                    ?d a fin:AgentResponse ; fin:answerStatus ?draftStatus .
                    FILTER(STR(?draftStatus) = "Draft")
                }
            }
        """,
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?msg ?summary ?goal_type WHERE {
                ?s a ex:Session ; ex:lastUserMessage ?msg ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalType ?goal_type ;
                   fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                OPTIONAL {
                    ?ctx fin:conversationIntent ?i .
                    ?i ex:summary ?summary .
                }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="msg", arg_name="user_text", strategy="FIRST"),
            InputBinding(query_variable="summary", arg_name="intent_summary", strategy="COALESCE"),
            InputBinding(query_variable="goal_type", arg_name="goal_type", strategy="FIRST"),
        ],
        output_template=GraphTemplate(
            root_class="fin:AgentResponse",
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:answerContent"),
                LiftingRule(json_path="status", ontology_predicate="fin:answerStatus"),
                LiftingRule(json_path="response_type", ontology_predicate="fin:responseType"),
            ],
        ),
        merge_policy="workbench",
    ),

    OperatorSpec(
        id="WebSearchGeneral",
        description="Recupera informacion externa general para enriquecer la respuesta.",
        tool_name="web_search_general",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
                ?s a ex:Session ; ex:lastUserMessage ?msg ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                FILTER NOT EXISTS {
                    ?a a fin:AgentResponse ; fin:answerStatus ?status .
                    FILTER(STR(?status) = "Delivered")
                }
            }
        """,
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?msg ?summary WHERE {
                ?s a ex:Session ; ex:lastUserMessage ?msg ; ex:hasDeliberativeContext ?ctx .
                OPTIONAL {
                    ?ctx fin:conversationIntent ?i .
                    ?i ex:summary ?summary .
                }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="msg", arg_name="query", strategy="FIRST"),
            InputBinding(query_variable="summary", arg_name="intent_summary", strategy="COALESCE"),
        ],
        output_template=GraphTemplate(
            root_class="fin:NewsItem",
            id_fields=["url", "title"],
            id_strategy="stable",
            attributes=[
                LiftingRule(json_path="title", ontology_predicate="rdfs:label"),
                LiftingRule(json_path="url", ontology_predicate="fin:sourceUrl"),
                LiftingRule(json_path="content", ontology_predicate="rdfs:comment"),
                LiftingRule(json_path="score", ontology_predicate="fin:confidence", data_type="decimal"),
                LiftingRule(json_path="query", ontology_predicate="ex:summary"),
            ],
        ),
        merge_policy="workbench",
    ),

    OperatorSpec(
        id="Synthesize",
        description="Sintetiza borradores y evidencia disponible en un nuevo borrador estructurado.",
        tool_name="synthesize_answer",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
                ?s a ex:Session ; ex:lastUserMessage ?msg ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                {
                    ?d a fin:AgentResponse ; fin:answerStatus ?draftStatus .
                    FILTER(STR(?draftStatus) = "Draft")
                } UNION {
                    ?n a fin:NewsItem .
                }
                FILTER NOT EXISTS {
                    ?a a fin:AgentResponse ; fin:answerStatus ?status .
                    FILTER(STR(?status) = "Delivered")
                }
            }
        """,
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            SELECT ?msg ?goal_type ?draft_content ?response_type ?evidence_json WHERE {
                ?s a ex:Session ; ex:lastUserMessage ?msg ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalType ?goal_type ;
                   fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                OPTIONAL {
                    ?d a fin:AgentResponse ;
                       fin:answerStatus ?draftStatus ;
                       fin:answerContent ?draft_content ;
                       fin:responseType ?response_type .
                    FILTER(STR(?draftStatus) = "Draft")
                }
                OPTIONAL {
                    SELECT (GROUP_CONCAT(CONCAT(COALESCE(STR(?title), ""), " ", COALESCE(STR(?url), ""), " ", COALESCE(STR(?content), "")); separator=" || ") AS ?evidence_json)
                    WHERE {
                        ?news a fin:NewsItem .
                        OPTIONAL { ?news rdfs:label ?title }
                        OPTIONAL { ?news fin:sourceUrl ?url }
                        OPTIONAL { ?news rdfs:comment ?content }
                    }
                }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="msg", arg_name="user_text", strategy="FIRST"),
            InputBinding(query_variable="goal_type", arg_name="goal_type", strategy="FIRST"),
            InputBinding(query_variable="draft_content", arg_name="draft_content", strategy="COALESCE"),
            InputBinding(query_variable="response_type", arg_name="response_type", strategy="COALESCE"),
            InputBinding(query_variable="evidence_json", arg_name="evidence_json", strategy="COALESCE"),
        ],
        output_template=GraphTemplate(
            root_class="fin:AgentResponse",
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:answerContent"),
                LiftingRule(json_path="status", ontology_predicate="fin:answerStatus"),
                LiftingRule(json_path="response_type", ontology_predicate="fin:responseType"),
            ],
        ),
        merge_policy="workbench",
    ),

    OperatorSpec(
        id="FinalizeAnswer",
        description="Produce el artefacto terminal de respuesta y lo vincula a la sesion.",
        tool_name="finalize_answer",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
                ?d a fin:AgentResponse ; fin:answerStatus ?draftStatus .
                FILTER(STR(?draftStatus) = "Draft")
                FILTER NOT EXISTS {
                    ?s a ex:Session ; ex:hasAnswer ?a .
                    ?a a fin:AgentResponse ; fin:answerStatus ?status .
                    FILTER(STR(?status) = "Delivered")
                }
            }
        """,
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?draft_content ?response_type WHERE {
                ?d a fin:AgentResponse ;
                   fin:answerStatus ?draftStatus ;
                   fin:answerContent ?draft_content .
                OPTIONAL { ?d fin:responseType ?response_type }
                FILTER(STR(?draftStatus) = "Draft")
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="draft_content", arg_name="draft_content", strategy="FIRST"),
            InputBinding(query_variable="response_type", arg_name="response_type", strategy="COALESCE"),
        ],
        output_template=GraphTemplate(
            root_class="fin:AgentResponse",
            session_link_predicate="ex:hasAnswer",
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:answerContent"),
                LiftingRule(json_path="status", ontology_predicate="fin:answerStatus"),
                LiftingRule(json_path="response_type", ontology_predicate="fin:responseType"),
            ],
        ),
        merge_policy="world",
    ),

    OperatorSpec(
        id="AskClarifyingQuestion",
        description="Genera una pregunta clarificadora cuando falta contexto para avanzar.",
        tool_name="ask_clarifying_question",
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalType ?goalType ;
                   fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
            }
        """,
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?goal_type ?summary WHERE {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalType ?goal_type ;
                   fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                OPTIONAL {
                    ?ctx fin:conversationIntent ?i .
                    ?i ex:summary ?summary .
                }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="goal_type", arg_name="goal_type", strategy="FIRST"),
            InputBinding(query_variable="summary", arg_name="intent_summary", strategy="COALESCE"),
        ],
        output_template=GraphTemplate(
            root_class="fin:Question",
            attributes=[
                LiftingRule(json_path="question", ontology_predicate="rdfs:comment"),
            ]
        ),
        merge_policy="workbench"
    ),

    OperatorSpec(
        id="GenerateThesis",
        description="Genera el documento final de tesis de inversión.",
        tool_name="materialize_and_generate_thesis",

        # Precondición RELAJADA: hay empresas en el WS con al menos
        # algún dato de enriquecimiento (métrica O noticia) Y no hay
        # tesis finalizada aún.
        # La herramienta materialize_and_generate_thesis ya maneja
        # gracefully los datos faltantes con fallbacks internos.
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                ?c a fin:Company .
                # Al menos UN dato de enriquecimiento (métrica O noticia)
                {
                    ?enrich a fin:MarketMetric ;
                            fin:aboutEntity ?c .
                }
                UNION
                {
                    ?enrich a fin:NewsItem ;
                            fin:aboutEntity ?c .
                }
                # No hay tesis finalizada
                FILTER NOT EXISTS {
                    ?t a fin:InvestmentThesis ;
                       fin:thesisStatus ?status .
                    FILTER(STR(?status) = "Finalized")
                }
            }
        """,

        # Args: query dummy — la herramienta materializa el grafo internamente
        argument_query="SELECT ?dummy WHERE { BIND('true' as ?dummy) }",
        inputs=[],

        # Lifting: crear InvestmentThesis anclada a la sesión
        output_template=GraphTemplate(
            root_class="fin:InvestmentThesis",
            session_link_predicate="ex:hasThesis",
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:thesisContent"),
                LiftingRule(json_path="status", ontology_predicate="fin:thesisStatus")
            ]
        )
    )
]


