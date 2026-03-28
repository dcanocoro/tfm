from __future__ import annotations

from typing import Any, Literal, Union

from pydantic import BaseModel, Field


class CreateConceptEffect(BaseModel):
    action: Literal["create"]
    concept_type: str
    local_id: str
    attributes: dict[str, Any] = Field(default_factory=dict)


class LinkConceptsEffect(BaseModel):
    action: Literal["link"]
    source_ref: str
    predicate: str
    target_ref: str


class TransitionConceptEffect(BaseModel):
    action: Literal["transition"]
    concept_ref: str
    new_status: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class EpistemicPayload(BaseModel):
    effects: list[Union[CreateConceptEffect, LinkConceptsEffect, TransitionConceptEffect]] = Field(default_factory=list)


class OperatorOutput(BaseModel):
    epistemic: EpistemicPayload
    narrative: str | None = None
