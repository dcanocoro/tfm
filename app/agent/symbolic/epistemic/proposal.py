from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from rdflib import Graph, Literal, RDF, URIRef
from rdflib.namespace import XSD

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.epistemic.invariants import InvariantChecker
from app.agent.symbolic.epistemic.payload import (
    CreateConceptEffect,
    EpistemicPayload,
    LinkConceptsEffect,
    TransitionConceptEffect,
)
from app.agent.symbolic.epistemic.registry import REGISTRY
from app.agent.symbolic.ontology_ops.namespaces import EX, FIN
from app.agent.symbolic.workbench.api import WorkbenchAPI


@dataclass
class AtomicPatch:
    triples_to_add: list[tuple]
    triples_to_remove: list[tuple]
    operator_id: str
    h_delta_claimed: float
    h_delta_actual: float | None = None


@dataclass
class RejectedProposal:
    operator_id: str
    phase: str
    reason: str
    failed_effect_index: int | None = None
    details: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ProposalRejectedError(RuntimeError):
    def __init__(self, proposal: RejectedProposal):
        super().__init__(proposal.reason)
        self.proposal = proposal


class GraphQueryAdapter:
    """BeliefBase-like read API backed by a concrete RDFLib graph."""

    def __init__(self, graph: Graph):
        self.graph = graph

    def ask(self, sparql_query: str, target: str = "workbench") -> bool:
        return bool(self.graph.query(sparql_query).askAnswer)

    def select(self, sparql_query: str, target: str = "workbench", preferred_target: str | None = None) -> list[dict[str, Any]]:
        res = self.graph.query(sparql_query)
        rows: list[dict[str, Any]] = []
        for row in res:
            row_dict: dict[str, Any] = {}
            if hasattr(res, "vars"):
                for var in res.vars:
                    val = row[var]
                    row_dict[str(var)] = str(val) if val is not None else None
            rows.append(row_dict)
        return rows

    def count(self, sparql_select_with_count: str, target: str = "workbench") -> int:
        rows = self.select(sparql_select_with_count)
        if not rows:
            return 0
        raw = next(iter(rows[0].values()), 0)
        try:
            return int(float(str(raw)))
        except Exception:
            return 0

    def select_one(self, sparql_query: str, variable: str, target: str = "workbench") -> str | None:
        rows = self.select(sparql_query)
        if not rows:
            return None
        value = rows[0].get(variable)
        return str(value) if value is not None else None


class ProposalCompiler:
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base
        self.workbench_api = WorkbenchAPI(belief_base)
        self.invariant_checker = InvariantChecker()

    def compile(self, effects: list, operator_id: str, target_graph: str = "workbench") -> AtomicPatch | RejectedProposal:
        if target_graph not in {"workbench", "world"}:
            return RejectedProposal(
                operator_id=operator_id,
                phase="target_graph",
                reason=f"Unsupported target graph '{target_graph}'.",
            )

        claimed_h = float(
            sum(float(getattr(effect, "h_contribution", 0.0) or 0.0) for effect in effects)
        )
        base_graph = Graph()
        base_graph += self.belief_base._get_target_graph(target_graph)
        self.belief_base._bind_prefixes(base_graph)

        adds: list[tuple] = []
        removes: list[tuple] = []
        created_in_batch: dict[str, str] = {}

        for index, effect in enumerate(effects):
            rejection = self._resolve_effect(effect, index, operator_id, target_graph, base_graph, created_in_batch, adds, removes)
            if rejection is not None:
                rejection.h_delta_claimed = claimed_h if hasattr(rejection, "h_delta_claimed") else None
                return rejection

        shadow_graph = Graph()
        shadow_graph += base_graph
        self.belief_base._bind_prefixes(shadow_graph)
        for triple in removes:
            shadow_graph.remove(triple)
        for triple in adds:
            shadow_graph.add(triple)

        try:
            violations = self.invariant_checker.check_all(GraphQueryAdapter(shadow_graph), target=target_graph)
        except Exception as exc:
            return RejectedProposal(
                operator_id=operator_id,
                phase="invariant_check",
                reason=f"Failed to evaluate invariants: {exc}",
            )

        if violations:
            first = violations[0]
            return RejectedProposal(
                operator_id=operator_id,
                phase="invariant_check",
                reason=first.detail,
                details={
                    "rule": first.rule,
                    "concept_uri": first.concept_uri,
                    "concept_type": first.concept_type,
                    "violations": [
                        {
                            "rule": violation.rule,
                            "concept_uri": violation.concept_uri,
                            "concept_type": violation.concept_type,
                            "detail": violation.detail,
                        }
                        for violation in violations
                    ],
                },
            )

        return AtomicPatch(
            triples_to_add=adds,
            triples_to_remove=removes,
            operator_id=operator_id,
            h_delta_claimed=claimed_h,
        )

    def _resolve_effect(
        self,
        effect: CreateConceptEffect | LinkConceptsEffect | TransitionConceptEffect,
        index: int,
        operator_id: str,
        target_graph: str,
        base_graph: Graph,
        created_in_batch: dict[str, str],
        adds: list[tuple],
        removes: list[tuple],
    ) -> RejectedProposal | None:
        if effect.action == "create":
            return self._resolve_create(effect, index, operator_id, target_graph, created_in_batch, adds)
        if effect.action == "link":
            return self._resolve_link(effect, index, operator_id, target_graph, base_graph, created_in_batch, adds)
        if effect.action == "transition":
            return self._resolve_transition(effect, index, operator_id, target_graph, base_graph, created_in_batch, adds, removes)
        return RejectedProposal(
            operator_id=operator_id,
            phase="validation",
            reason=f"Unsupported epistemic effect action '{effect.action}'.",
            failed_effect_index=index,
        )

    def _resolve_create(
        self,
        effect: CreateConceptEffect,
        index: int,
        operator_id: str,
        target_graph: str,
        created_in_batch: dict[str, str],
        adds: list[tuple],
    ) -> RejectedProposal | None:
        try:
            REGISTRY.validate_attributes(effect.concept_type, effect.attributes)
            self.workbench_api.validate_attribute_types(effect.concept_type, effect.attributes)
        except Exception as exc:
            return RejectedProposal(
                operator_id=operator_id,
                phase="registry_validation",
                reason=str(exc),
                failed_effect_index=index,
            )

        uri = self.workbench_api.mint_concept_uri(effect.concept_type, effect.local_id)
        created_in_batch[effect.local_id] = uri
        graph = self.workbench_api.build_concept_graph(effect.concept_type, URIRef(uri), effect.attributes, target_graph=target_graph)
        adds.extend(list(graph))
        return None

    def _resolve_link(
        self,
        effect: LinkConceptsEffect,
        index: int,
        operator_id: str,
        target_graph: str,
        base_graph: Graph,
        created_in_batch: dict[str, str],
        adds: list[tuple],
    ) -> RejectedProposal | None:
        resolved_source = self._resolve_ref(effect.source_ref, created_in_batch, base_graph, target_graph)
        if isinstance(resolved_source, RejectedProposal):
            resolved_source.failed_effect_index = index
            return resolved_source
        resolved_target = self._resolve_ref(effect.target_ref, created_in_batch, base_graph, target_graph)
        if isinstance(resolved_target, RejectedProposal):
            resolved_target.failed_effect_index = index
            return resolved_target

        source_type = self._resolve_concept_type(str(resolved_source), base_graph, adds)
        if source_type is None:
            return RejectedProposal(
                operator_id=operator_id,
                phase="registry_validation",
                reason=f"Unable to determine source concept type for '{resolved_source}'.",
                failed_effect_index=index,
            )
        spec = REGISTRY.get(source_type)
        if effect.predicate not in spec.valid_relations:
            return RejectedProposal(
                operator_id=operator_id,
                phase="registry_validation",
                reason=f"Relation '{effect.predicate}' is invalid for {source_type}.",
                failed_effect_index=index,
            )

        adds.append(
            (
                URIRef(str(resolved_source)),
                self.workbench_api.resolve_control_predicate(effect.predicate),
                URIRef(str(resolved_target)),
            )
        )
        return None

    def _resolve_transition(
        self,
        effect: TransitionConceptEffect,
        index: int,
        operator_id: str,
        target_graph: str,
        base_graph: Graph,
        created_in_batch: dict[str, str],
        adds: list[tuple],
        removes: list[tuple],
    ) -> RejectedProposal | None:
        resolved_ref = self._resolve_ref(effect.concept_ref, created_in_batch, base_graph, target_graph)
        if isinstance(resolved_ref, RejectedProposal):
            resolved_ref.failed_effect_index = index
            return resolved_ref

        concept_type = self._resolve_concept_type(str(resolved_ref), base_graph, adds)
        if concept_type is None:
            return RejectedProposal(
                operator_id=operator_id,
                phase="registry_validation",
                reason=f"Unable to determine concept type for '{resolved_ref}'.",
                failed_effect_index=index,
            )

        spec = REGISTRY.get(concept_type)
        if effect.new_status is not None and spec.valid_statuses and effect.new_status not in spec.valid_statuses:
            return RejectedProposal(
                operator_id=operator_id,
                phase="registry_validation",
                reason=f"Invalid status '{effect.new_status}' for {concept_type}.",
                failed_effect_index=index,
            )

        try:
            metadata_adds, metadata_removes = self.workbench_api.build_transition_metadata(str(resolved_ref), effect.metadata)
        except Exception as exc:
            return RejectedProposal(
                operator_id=operator_id,
                phase="registry_validation",
                reason=str(exc),
                failed_effect_index=index,
            )

        if effect.new_status is not None:
            removes.append((URIRef(str(resolved_ref)), FIN.status, None))
            adds.append((URIRef(str(resolved_ref)), FIN.status, Literal(effect.new_status)))

        removes.extend(metadata_removes)
        adds.extend(metadata_adds)

        if bool((effect.metadata or {}).get("cascade_retraction")):
            removes.extend(self.workbench_api.build_cascade_retraction_removals(str(resolved_ref), base_graph, adds))
        return None

    def _resolve_ref(
        self,
        ref: str,
        created_in_batch: dict[str, str],
        base_graph: Graph,
        target_graph: str,
    ) -> str | RejectedProposal:
        if ref in created_in_batch:
            return created_in_batch[ref]

        if self.workbench_api.uri_exists(ref, graph=base_graph):
            return ref

        return RejectedProposal(
            operator_id="",
            phase="reference_resolution",
            reason=f"Unresolvable reference '{ref}' in target graph '{target_graph}'.",
        )

    def _resolve_concept_type(self, uri: str, base_graph: Graph, pending_adds: list[tuple]) -> str | None:
        uri_ref = URIRef(uri)
        for subject, predicate, obj in reversed(pending_adds):
            if subject == uri_ref and predicate == RDF.type:
                return self.workbench_api.concept_type_from_rdf_class(str(obj))

        for obj in base_graph.objects(uri_ref, RDF.type):
            concept_type = self.workbench_api.concept_type_from_rdf_class(str(obj))
            if concept_type is not None:
                return concept_type
        return None
