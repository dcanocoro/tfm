from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable


class QuestionStatus(str, Enum):
    OPEN = "Open"
    PARTIALLY_ANSWERED = "PartiallyAnswered"
    ANSWERED = "Answered"


class QuestionType(str, Enum):
    FACTUAL = "Factual"
    CAUSAL = "Causal"
    COMPARATIVE = "Comparative"
    EVALUATIVE = "Evaluative"


class HypothesisStatus(str, Enum):
    OPEN = "Open"
    SUPPORTED = "Supported"
    REFUTED = "Refuted"
    UNCERTAIN = "Uncertain"
    RETRACTED = "Retracted"
    CHALLENGED = "Challenged"


class EvidenceStatus(str, Enum):
    RAW = "Raw"
    ASSESSED = "Assessed"
    LINKED = "Linked"
    DISCARDED = "Discarded"


class EvidenceModality(str, Enum):
    DOCUMENT = "Document"
    DATA_POINT = "DataPoint"
    INFERENCE = "Inference"
    USER_STATEMENT = "UserStatement"


class GapCriticality(str, Enum):
    BLOCKING = "Blocking"
    IMPORTANT = "Important"
    OPTIONAL = "Optional"


class GapStatus(str, Enum):
    OPEN = "Open"
    RESOLVED = "Resolved"
    WAIVED = "Waived"


class ConflictSeverity(str, Enum):
    CRITICAL = "Critical"
    MODERATE = "Moderate"
    MINOR = "Minor"


class ConflictStatus(str, Enum):
    ACTIVE = "Active"
    RESOLVED = "Resolved"
    ACCEPTED = "Accepted"


class AssumptionOrigin(str, Enum):
    USER_PROVIDED = "UserProvided"
    DOMAIN_KNOWLEDGE = "DomainKnowledge"
    INFERRED = "Inferred"


class AssumptionStatus(str, Enum):
    ACTIVE = "Active"
    CHALLENGED = "Challenged"
    RETRACTED = "Retracted"


@dataclass(frozen=True)
class EpistemicConceptSpec:
    type_id: str
    rdf_class: str
    valid_statuses: tuple[str, ...] = ()
    required_attributes: tuple[str, ...] = ()
    optional_attributes: tuple[str, ...] = ()
    valid_relations: tuple[str, ...] = ()


@dataclass
class EpistemicConceptRegistry:
    specs: Dict[str, EpistemicConceptSpec] = field(default_factory=dict)

    def get(self, concept_type: str) -> EpistemicConceptSpec:
        if concept_type not in self.specs:
            raise KeyError(f"Unknown concept type: {concept_type}")
        return self.specs[concept_type]

    def has(self, concept_type: str) -> bool:
        return concept_type in self.specs

    def validate_attributes(self, concept_type: str, attributes: dict) -> None:
        spec = self.get(concept_type)
        missing = [name for name in spec.required_attributes if name not in attributes]
        if missing:
            raise ValueError(f"{concept_type} missing required attributes: {missing}")
        if "status" in attributes and spec.valid_statuses and attributes["status"] not in spec.valid_statuses:
            raise ValueError(f"Invalid status '{attributes['status']}' for {concept_type}")

    def iter_specs(self) -> Iterable[EpistemicConceptSpec]:
        return self.specs.values()


REGISTRY = EpistemicConceptRegistry(
    specs={
        "EpistemicQuestion": EpistemicConceptSpec(
            type_id="EpistemicQuestion",
            rdf_class="fin:EpistemicQuestion",
            valid_statuses=tuple(status.value for status in QuestionStatus),
            required_attributes=("content", "status", "questionType"),
            optional_attributes=("confidence",),
            valid_relations=("fin:addressedBy", "fin:answeredBy"),
        ),
        "EpistemicSubQuestion": EpistemicConceptSpec(
            type_id="EpistemicSubQuestion",
            rdf_class="fin:EpistemicSubQuestion",
            valid_statuses=tuple(status.value for status in QuestionStatus),
            required_attributes=("content", "status", "questionType"),
            optional_attributes=("confidence", "priority", "coverageDelta"),
            valid_relations=("fin:addressedBy", "fin:answeredBy", "fin:parentQuestion"),
        ),
        "EpistemicHypothesis": EpistemicConceptSpec(
            type_id="EpistemicHypothesis",
            rdf_class="fin:EpistemicHypothesis",
            valid_statuses=tuple(status.value for status in HypothesisStatus),
            required_attributes=("content", "status", "confidence"),
            optional_attributes=("description", "priority", "coverageDelta"),
            valid_relations=("fin:supportedBy", "fin:contradictedBy", "fin:requiresGap"),
        ),
        "EpistemicEvidence": EpistemicConceptSpec(
            type_id="EpistemicEvidence",
            rdf_class="fin:EpistemicEvidence",
            valid_statuses=tuple(status.value for status in EvidenceStatus),
            required_attributes=("content", "status", "strength", "modality"),
            optional_attributes=("source", "description", "relevance", "coverageDelta"),
            valid_relations=("fin:supportsHypothesis", "fin:contradictsHypothesis", "fin:resolvesGap"),
        ),
        "EpistemicWarrant": EpistemicConceptSpec(
            type_id="EpistemicWarrant",
            rdf_class="fin:EpistemicWarrant",
            valid_statuses=(),
            required_attributes=("rule", "domain", "strength", "defeasible"),
            optional_attributes=("description",),
            valid_relations=("fin:connectsEvidence", "fin:connectsHypothesis", "fin:challengedByConflict"),
        ),
        "EpistemicGap": EpistemicConceptSpec(
            type_id="EpistemicGap",
            rdf_class="fin:EpistemicGap",
            valid_statuses=tuple(status.value for status in GapStatus),
            required_attributes=("description", "criticality", "status"),
            optional_attributes=(),
            valid_relations=("fin:blocksHypothesis", "fin:resolvedByEvidence"),
        ),
        "EpistemicConflict": EpistemicConceptSpec(
            type_id="EpistemicConflict",
            rdf_class="fin:EpistemicConflict",
            valid_statuses=tuple(status.value for status in ConflictStatus),
            required_attributes=("description", "severity", "status"),
            optional_attributes=("resolution",),
            valid_relations=("fin:conflictBetween", "fin:conflictResolution"),
        ),
        "EpistemicAssumption": EpistemicConceptSpec(
            type_id="EpistemicAssumption",
            rdf_class="fin:EpistemicAssumption",
            valid_statuses=tuple(status.value for status in AssumptionStatus),
            required_attributes=("content", "origin", "defeasible", "status"),
            optional_attributes=(),
            valid_relations=("fin:supportsWarrant", "fin:challengedByEvidence"),
        ),
        "ArtifactFragment": EpistemicConceptSpec(
            type_id="ArtifactFragment",
            rdf_class="fin:ArtifactFragment",
            required_attributes=("content",),
            optional_attributes=("workbenchRef", "superseded"),
            valid_relations=("fin:workbenchRef",),
        ),
    }
)
