from __future__ import annotations
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class InputBinding(BaseModel):
    """Regla para extraer un argumento del Grafo y pasarlo a la Herramienta."""
    query_variable: str
    arg_name: str
    strategy: str = "FIRST" 

class LiftingRule(BaseModel):
    """Regla para mapear un campo del JSON de salida a una propiedad RDF."""
    json_path: str
    ontology_predicate: str
    data_type: str = "string"

    # --- Semantic Lifting v2 ---
    value_kind: str = "literal"
    entity_class: Optional[str] = None

class CrossReferenceRule(BaseModel):
    """
    Regla para vincular la nueva entidad con una existente en el grafo (ej. métrica -> empresa).
    Usa 'source_predicate' como clave para buscar en 'lookup_class' vía 'lookup_predicate'.
    """
    source_predicate: str
    lookup_class: str
    lookup_predicate: str
    link_predicate: str
    target_graph: str = "world"

class GraphTemplate(BaseModel):
    """Plantilla que define la estructura del subgrafo RDF a generar desde el output."""
    root_class: str
    attributes: List[LiftingRule] = []

    nested_objects: Dict[str, 'GraphTemplate'] = {}
    parent_relation_predicate: Optional[str] = None 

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
    """Especificación de una Acción: combina herramienta, precondiciones lógicas y lifting semántico."""
    id: str
    description: str
    tool_name: str

    # Lógica Simbólica
    precondition: str
    argument_query: str
    argument_query_target: str = "union"
    """Preferred query target for argument binding. Executor may fall back to union."""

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

    control_effect: Optional["ControlFact"] = None
    """Optional control-layer fact to write in workbench when operator completes successfully."""

    section_update_output_key: Optional[str] = None
    """Optional output key containing section status updates to persist directly in workbench."""

    expected_effects: List[str] = Field(default_factory=list)
    """Optional textual effects to help learned/LLM policies choose better actions."""

    tags: List[str] = Field(default_factory=list)
    """Optional lightweight labels for planning policies."""

class GoalSpec(BaseModel):
    """Especificación declarativa de un objetivo, su condición de éxito y heurísticas de planificación."""
    id: str
    description: str
    condition: str
    intent_types: List[str] = Field(default_factory=list)
    operator_bias: List[str] = Field(default_factory=list)
    subgoals: List[str] = Field(default_factory=list)
    condition_template: Optional[str] = None


class ArtifactSectionSpec(BaseModel):
    """Declarative section definition for an output artifact."""
    id: str
    label: str
    required: bool = True
    description: Optional[str] = None


class ArtifactSpec(BaseModel):
    """Artifact contract used by planner/tools to shape and validate outputs."""
    id: str
    description: str
    sections: List[ArtifactSectionSpec] = Field(default_factory=list)
    completion_condition: str
    max_depth_hint: int = 4
    content_schema: Dict[str, Any] = Field(default_factory=dict)
    response_type: Optional[str] = None
    goal_types: List[str] = Field(default_factory=list)
    operator_bias: List[str] = Field(default_factory=list)


class GoalActivation(BaseModel):
    goal_id: str
    params: Dict[str, Any] = Field(default_factory=dict)
    artifact_type: Optional[str] = None
    user_summary: str = ""
    confidence: float = 1.0
    ambiguous: bool = False
    ambiguity_reason: Optional[str] = None


class ControlFact(BaseModel):
    """Declarative control-layer fact emitted by an operator."""
    predicate: str
    value: Any = True
    scope: Optional[str] = None
