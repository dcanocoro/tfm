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
    data_type: str = "string" # decimal, integer, datetime, string

class GraphTemplate(BaseModel):
    """Plantilla para construir el subgrafo de salida."""
    root_class: str           # Clase RDF del nodo principal (ej. "fin:Company")
    attributes: List[LiftingRule] = []
    # Para estructuras anidadas (ej. Noticia -> Claims)
    nested_objects: Dict[str, 'GraphTemplate'] = {} 
    parent_relation_predicate: Optional[str] = None # Cómo se une el anidado al padre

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
        
        # Lifting: Crear nodo InvestorProfile
        output_template=GraphTemplate(
            root_class="fin:InvestorProfile",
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
        
        # Lifting: Guardar los parámetros de la estrategia
        output_template=GraphTemplate(
            root_class="fin:QuantitativeStrategy",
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
        
        # Lifting: Crear Nodos Company.
        # NOTA: La herramienta devuelve una lista de dicts. El motor iterará creando instancias.
        output_template=GraphTemplate(
            root_class="fin:Company",
            attributes=[
                LiftingRule(json_path="symbol", ontology_predicate="fin:ticker"),
                LiftingRule(json_path="sector", ontology_predicate="fin:inSector"), # Simplificación string->URI
                LiftingRule(json_path="description", ontology_predicate="rdfs:comment")
            ]
        )
    ),

    # ---------------------------------------------------------
    # OP 4: Análisis / Métricas (Populate Data)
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
        
        # Lifting: Crear Nodos Observation (Métricas)
        # La herramienta devuelve: [{"symbol": "AAPL", "metric_name": "total_return", "value": 0.5}, ...]
        output_template=GraphTemplate(
            root_class="fin:MarketMetric",
            attributes=[
                LiftingRule(json_path="metric_name", ontology_predicate="fin:observedMetric"),
                LiftingRule(json_path="value", ontology_predicate="fin:metricValue", data_type="decimal"),
                LiftingRule(json_path="symbol", ontology_predicate="fin:ticker") 
                # Nota: En el SemanticExecutor deberemos vincular este ticker al nodo Company existente
            ]
        )
    ),

    # ---------------------------------------------------------
    # OP 5: Articulación / Tesis Final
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
        
        # Lifting: Guardar el texto de la tesis
        output_template=GraphTemplate(
            root_class="fin:InvestmentThesis",
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:thesisContent"),
                # [FIX]: Added status lifting rule to satisfy goal condition
                LiftingRule(json_path="status", ontology_predicate="fin:thesisStatus")
            ]
        )
    )
]
