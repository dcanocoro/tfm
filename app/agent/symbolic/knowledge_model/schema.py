from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class InputBinding(BaseModel):
    """Regla para extraer un argumento del grafo y pasarlo a la herramienta."""

    query_variable: str
    arg_name: str
    strategy: str = "FIRST"


class GraphTemplate(BaseModel):
    root_class: str
    session_link_predicate: Optional[str] = None
    replace_session_link_existing: bool = False


class OperatorSpec(BaseModel):
    """Especificación de una acción deliberativa."""

    id: str
    description: str
    tool_name: str
    precondition: str
    argument_query: str
    argument_query_target: str = "union"
    inputs: List[InputBinding]
    expected_effects: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    precondition_kind: str = "sparql"
    precondition_mode: str = "all"
    epistemic_preconditions: List["EpistemicPrecondition"] = Field(default_factory=list)
    epistemic_effects: List["EpistemicEffectSpec"] = Field(default_factory=list)
    expected_h_delta: Optional[float] = None
    output_template: GraphTemplate
    output_contract: str = "epistemic"
    merge_policy: str = "workbench"
    narrative_contract: Optional[str] = None
    tool_binding_source: str = "sparql"
    sufficiency_required: bool = False


class EpistemicEffectSpec(BaseModel):
    action: str
    concept_type: Optional[str] = None
    predicate: Optional[str] = None
    expected_status_change: Optional[str] = None
    h_contribution: float = 0.0


class EpistemicPrecondition(BaseModel):
    concept_type: str
    status: Optional[str] = None
    relation: Optional[str] = None
    negated: bool = False


OperatorSpec.model_rebuild()
