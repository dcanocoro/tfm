from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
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

