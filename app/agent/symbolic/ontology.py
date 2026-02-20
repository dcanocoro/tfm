from typing import List, Dict, Optional, Any, Union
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

# ==========================================
# 2. NAMESPACES & CONSTANTS
# ==========================================

from .namespaces import FIN, EX, USER

# ==========================================
# 3. GOALS (Teleología)
# ==========================================
# Definen cuándo el agente ha terminado su trabajo.

GOALS = [
    {
        "id": "ThesisGenerated",
        "description": "Existe una tesis de inversión finalizada en la sesión actual.",
        "condition": """
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session .
                ?s ex:hasThesis ?t .
                ?t a fin:InvestmentThesis .
                ?t fin:thesisStatus "Finalized" .
            }
        """
    }
]

# ==========================================
# 4. OPERATORS (Espacio de Acciones)
# ==========================================
# Flujo Mínimo: Profile -> Strategy -> Screen -> Analyze -> Thesis

OPERATORS = [
    # ---------------------------------------------------------
    # OP 1: Grounding / Entender al Usuario
    # ---------------------------------------------------------
    OperatorSpec(
        id="ExtractInvestorProfile",
        description="Extrae el perfil de inversor del texto del usuario.",
        tool_name="parse_investor_profile",
        
        # Precondición: Tenemos input del usuario, pero NO tenemos un perfil creado en esta sesión.
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:lastUserMessage ?msg .
                FILTER NOT EXISTS { ?s ex:hasProfile ?p }
            }
        """,
        
        # Args: Sacar el texto del usuario
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?msg WHERE { ?s a ex:Session ; ex:lastUserMessage ?msg . }
        """,
        inputs=[
            InputBinding(query_variable="msg", arg_name="user_text", strategy="FIRST")
        ],
        
        # Lifting: Crear nodo InvestorProfile y anclarlo a la sesión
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
    OperatorSpec(
        id="FormulateStrategy",
        description="Traduce el perfil abstracto en reglas numéricas de filtrado.",
        tool_name="create_quant_strategy",
        
        # Precondición: Tenemos perfil, pero NO estrategia.
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasProfile ?p .
                FILTER NOT EXISTS { ?s ex:hasStrategy ?st }
            }
        """,
        
        # Args: Construimos un JSON "fake" concatenando propiedades RDF para la herramienta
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
        
        # Lifting: Guardar los parámetros de la estrategia y anclarla a la sesión
        output_template=GraphTemplate(
            root_class="fin:QuantitativeStrategy",
            session_link_predicate="ex:hasStrategy",
            attributes=[
                LiftingRule(json_path="max_pe", ontology_predicate="fin:targetMaxPE", data_type="decimal"),
                LiftingRule(json_path="min_market_cap", ontology_predicate="fin:targetMinCap", data_type="decimal"),
                LiftingRule(json_path="sector", ontology_predicate="fin:targetSector"),
                LiftingRule(json_path="rationale", ontology_predicate="fin:rationale")
            ]
        )
    ),

    # ---------------------------------------------------------
    # OP 3: Percepción / Screening (Build Universe)
    # ---------------------------------------------------------
    OperatorSpec(
        id="BuildUniverse",
        description="Busca empresas que cumplan la estrategia.",
        tool_name="screen_companies",
        
        # Precondición: Tenemos estrategia, pero el WorkingSet está vacío de candidatos.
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
        
        # Args: Extraer los números de la estrategia
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?pe ?cap ?sec WHERE {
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
            InputBinding(query_variable="sec", arg_name="sector")
        ],
        
        # Lifting: Crear Nodos Company y vincularlos al WorkingSet.
        # NOTA: La herramienta devuelve una lista de dicts. El motor itera creando instancias.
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
    # OP 4: Web Intelligence (Busqueda Externa)
    # ---------------------------------------------------------
    OperatorSpec(
        id="WebSearchCompany",
        description="Busca evidencia web reciente y la eleva a Claims/EvidenceItems/Sources.",
        tool_name="web_search_company",

        # --- Semantic Lifting v2 ---
        extraction_mode="llm",
        output_schema={
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string"},
                    "claim_text": {"type": "string"},
                    "polarity": {"type": "string", "enum": ["Pro", "Con", "Neutral"]},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    "evidence": {
                        "type": "object",
                        "properties": {
                            "evidence_type": {"type": "string"},
                            "evidence_excerpt": {"type": "string"},
                            "source": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "url": {"type": "string"},
                                    "published_at": {"type": "string"}
                                }
                            }
                        }
                    }
                }
            }
        },
        staging_on_fail=True,

        # Precondicion amplia: hay entidad analizable (Company en WorkingSet)
        # y aun no existe claim soportado por evidencia web para esa entidad.
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                ?c a fin:Company ; fin:ticker ?ticker .
                FILTER NOT EXISTS {
                    ?claim a fin:Claim ;
                           fin:aboutEntity ?c ;
                           fin:supportedBy ?ev .
                    ?ev fin:sourceReference ?src .
                    ?src a fin:NewsItem .
                }
            }
        """,

        # Argumentos flexibles (ticker + metadatos opcionales)
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?ticker ?company_name ?sector ?country WHERE {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                ?c a fin:Company ; fin:ticker ?ticker .
                OPTIONAL { ?c fin:companyName ?company_name }
                OPTIONAL { ?c fin:inSector ?sector }
                OPTIONAL { ?c fin:country ?country }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="ticker", arg_name="ticker", strategy="FIRST"),
            InputBinding(query_variable="company_name", arg_name="company_name", strategy="COALESCE"),
            InputBinding(query_variable="sector", arg_name="sector", strategy="COALESCE"),
            InputBinding(query_variable="country", arg_name="country", strategy="COALESCE")
        ],

        # Lifting fuerte:
        # Claim --fin:supportedBy--> EvidenceItem --fin:sourceReference--> NewsItem
        # Claim --fin:aboutEntity--> Company (via cross-reference por ticker)
        output_template=GraphTemplate(
            root_class="fin:Claim",
            id_fields=["id", "ticker", "entity"],
            id_strategy="stable",
            required_fields=["ticker", "claim_text", "evidence.source.url", "evidence.source.published_at"],
            min_confidence=0.6,
            cross_references=[
                CrossReferenceRule(
                    source_predicate="fin:ticker",
                    lookup_class="fin:Company",
                    lookup_predicate="fin:ticker",
                    link_predicate="fin:aboutEntity"
                )
            ],
            attributes=[
                LiftingRule(json_path="claim_text", ontology_predicate="fin:claimText"),
                LiftingRule(json_path="polarity", ontology_predicate="fin:polarity"),
                LiftingRule(json_path="confidence", ontology_predicate="fin:confidence", data_type="decimal"),
                LiftingRule(json_path="ticker", ontology_predicate="fin:ticker")
            ],
            nested_objects={
                "evidence": GraphTemplate(
                    root_class="fin:EvidenceItem",
                    parent_relation_predicate="fin:supportedBy",
                    attributes=[
                        LiftingRule(json_path="evidence_type", ontology_predicate="fin:evidenceType"),
                        LiftingRule(json_path="evidence_excerpt", ontology_predicate="rdfs:comment")
                    ],
                    nested_objects={
                        "source": GraphTemplate(
                            root_class="fin:NewsItem",
                            id_fields=["url", "id"],
                            id_strategy="stable",
                            parent_relation_predicate="fin:sourceReference",
                            attributes=[
                                LiftingRule(json_path="source_type", ontology_predicate="fin:sourceType"),
                                LiftingRule(json_path="title", ontology_predicate="rdfs:label"),
                                LiftingRule(json_path="url", ontology_predicate="fin:sourceUrl"),
                                LiftingRule(json_path="published_at", ontology_predicate="fin:createdAt", data_type="datetime")
                            ]
                        )
                    }
                )
            }
        )
    ),
    # ---------------------------------------------------------
    # OP 5: Analisis / Metricas (Populate Data)
    # ---------------------------------------------------------
    OperatorSpec(
        id="AnalyzeUniverse",
        description="Calcula métricas detalladas para el universo seleccionado.",
        tool_name="analyze_universe_metrics",
        
        # Precondición: Tenemos compañías en el WorkingSet, pero NO tienen datos recientes (Observation).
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
        
        # Args: Pasar TODOS los tickers (Strategy: ALL)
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
        
        # Lifting: Crear Nodos Observation (Métricas) y vincularlos al nodo Company existente.
        # La herramienta devuelve: [{"symbol": "AAPL", "metric_name": "total_return", "value": 0.5}, ...]
        output_template=GraphTemplate(
            root_class="fin:MarketMetric",
            id_fields=["symbol", "metric_name"],
            cross_references=[
                CrossReferenceRule(
                    source_predicate="fin:ticker",   # valor mapeado desde json_path="symbol"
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
    # OP 6: Articulación / Tesis Final
    # ---------------------------------------------------------
    OperatorSpec(
        id="GenerateThesis",
        description="Genera el documento final de tesis.",
        tool_name="materialize_and_generate_thesis",
        
        # Precondición: Tenemos métricas calculadas, falta la tesis.
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?obs a fin:MarketMetric . # Hay datos
                FILTER NOT EXISTS { ?t a fin:InvestmentThesis ; fin:thesisStatus "Finalized" }
            }
        """,
        
        # Args: Esta herramienta "Macro" lee la DB/Grafo internamente, no necesita args explícitos del binding
        # pero necesitamos pasarle el Contexto (que el Executor inyecta automáticamente).
        # Usamos una query dummy.
        argument_query="SELECT ?dummy WHERE { BIND('true' as ?dummy) }",
        inputs=[],
        
        # Lifting: Guardar el texto de la tesis y anclarla a la sesión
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

