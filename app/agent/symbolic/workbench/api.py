import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, List, Optional

from rdflib import Graph, Literal, RDF, URIRef
from rdflib.namespace import XSD

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.epistemic.registry import REGISTRY
from app.agent.symbolic.ontology_ops.namespaces import EX, FIN

logger = logging.getLogger(__name__)


class WorkbenchAPI:
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base
        self.session_id = belief_base.session_id

    def ensure_context(self):
        """Ensures a DeliberativeContext exists and is linked from the session."""
        context_uri = EX[f"DeliberativeContext_{self.session_id}"]

        exists = self.belief_base.ask(
            f"PREFIX fin: <{FIN}> ASK {{ <{context_uri}> a fin:DeliberativeContext }}",
            target="workbench",
        )

        if not exists:
            g_wb = Graph()
            g_wb.bind("ex", EX)
            g_wb.bind("fin", FIN)

            g_wb.add((context_uri, RDF.type, FIN.DeliberativeContext))
            g_wb.add((context_uri, EX.createdAt, Literal(datetime.now(timezone.utc).isoformat(), datatype=XSD.dateTime)))

            ws_uri = EX[f"WorkingSet_{self.session_id}"]
            g_wb.add((ws_uri, RDF.type, FIN.WorkingSet))
            g_wb.add((context_uri, FIN.workingSet, ws_uri))

            self.belief_base.merge_graph(g_wb, target="workbench")
            logger.info("Initialized DeliberativeContext and WorkingSet in Workbench: %s", context_uri)

        session_uri = self.belief_base.get_session_uri()
        link_exists = self.belief_base.ask(
            f"PREFIX ex: <{EX}> ASK {{ <{session_uri}> ex:hasDeliberativeContext <{context_uri}> }}",
            target="world",
        )

        if not link_exists:
            g_world = Graph()
            g_world.bind("ex", EX)
            g_world.add((session_uri, EX.hasDeliberativeContext, context_uri))
            self.belief_base.merge_graph(g_world, target="world")
            logger.info("Linked Session -> DeliberativeContext in World")

    def set_latest_user_message(self, text: str) -> None:
        if text is None:
            return

        context_uri = EX[f"DeliberativeContext_{self.session_id}"]
        msg_id = str(uuid.uuid4())[:8]
        msg_uri = EX[f"UserMessage_{self.session_id}_{msg_id}"]

        g = Graph()
        g.bind("ex", EX)
        g.bind("fin", FIN)
        g.add((msg_uri, RDF.type, FIN.UserMessage))
        g.add((msg_uri, EX.text, Literal(str(text))))
        g.add((msg_uri, EX.messageId, Literal(msg_id)))
        g.add((msg_uri, FIN.createdAt, Literal(datetime.now(timezone.utc).isoformat(), datatype=XSD.dateTime)))

        self.belief_base.update(
            f"""
            PREFIX ex: <{EX}>
            DELETE {{ <{context_uri}> ex:latestUserMessage ?m }}
            WHERE  {{ OPTIONAL {{ <{context_uri}> ex:latestUserMessage ?m }} }}
            """,
            target="workbench",
        )

        g.add((context_uri, EX.latestUserMessage, msg_uri))
        self.belief_base.merge_graph(g, target="workbench")
        logger.info("Set latest user message in workbench: %s", msg_uri)

    def clear_all_content_from_workbench(self) -> None:
        """Deletes rich content nodes that should no longer live in workbench."""
        self.belief_base.update(
            f"""
            PREFIX fin: <{FIN}>
            PREFIX ex: <{EX}>
            DELETE {{
                ?owner ?link ?content .
                ?content ?p ?o .
            }}
            WHERE {{
                VALUES ?contentClass {{ fin:AgentResponse fin:NewsItem fin:Question ex:ExecutionStep }}
                ?content a ?contentClass .
                OPTIONAL {{ ?content ?p ?o }}
                OPTIONAL {{ ?owner ?link ?content }}
            }}
            """,
            target="workbench",
        )
        logger.info(
            "Cleared rich content classes from workbench for session=%s (AgentResponse, NewsItem, Question, ExecutionStep)",
            self.session_id,
        )

    def clear_epistemic_session_content(self) -> None:
        concept_classes = " ".join(
            spec.rdf_class for spec in REGISTRY.iter_specs() if spec.rdf_class.startswith("fin:")
        )
        self.belief_base.update(
            f"""
            PREFIX fin: <{FIN}>
            PREFIX ex: <{EX}>
            DELETE {{
                ?owner ?link ?concept .
                ?concept ?p ?o .
                ?violation ?vp ?vo .
            }}
            WHERE {{
                VALUES ?conceptClass {{ {concept_classes} ex:InvariantViolation }}
                ?concept a ?conceptClass .
                OPTIONAL {{ ?concept ?p ?o }}
                OPTIONAL {{ ?owner ?link ?concept }}
                OPTIONAL {{
                    ?violation ex:forConcept ?concept .
                    ?violation ?vp ?vo .
                }}
            }}
            """,
            target="workbench",
        )

    def create_concept(
        self,
        concept_type: str,
        local_id: str,
        attributes: dict,
        links: list[tuple[str, str]] | None = None,
    ) -> str:
        if concept_type == "AgentResponse":
            return self._create_agent_response(attributes)

        REGISTRY.validate_attributes(concept_type, attributes)
        self.validate_attribute_types(concept_type, attributes)
        uri = URIRef(self.mint_concept_uri(concept_type, local_id))
        graph = self.build_concept_graph(concept_type, uri, attributes, target_graph="workbench")
        self.belief_base.merge_graph(graph, target="workbench")
        for predicate, target_uri in links or []:
            self.link_concepts(str(uri), predicate, target_uri)
        return str(uri)

    def resolve_local_ref(self, local_id: str, created_in_batch: dict[str, str]) -> str:
        if local_id in created_in_batch:
            return created_in_batch[local_id]
        return local_id

    def mint_concept_uri(self, concept_type: str, local_id: str) -> str:
        return str(EX[f"{concept_type}_{self.session_id}_{local_id}_{uuid.uuid4().hex[:8]}"])

    def transition_concept(self, uri: str, new_status: Optional[str], metadata: dict = {}) -> None:
        if new_status is not None:
            self.belief_base.update(
                f"""
                PREFIX fin: <{FIN}>
                DELETE {{ <{uri}> fin:status ?old }}
                INSERT {{ <{uri}> fin:status "{new_status}" }}
                WHERE  {{ OPTIONAL {{ <{uri}> fin:status ?old }} }}
                """,
                target="workbench",
            )
        metadata_adds, metadata_removes = self.build_transition_metadata(uri, metadata)
        for subject, predicate, _ in metadata_removes:
            self.belief_base.update(
                f"""
                DELETE {{ <{subject}> <{predicate}> ?old }}
                WHERE  {{ OPTIONAL {{ <{subject}> <{predicate}> ?old }} }}
                """,
                target="workbench",
            )
        if metadata_adds:
            graph = Graph()
            graph.bind("fin", FIN)
            graph.bind("ex", EX)
            for triple in metadata_adds:
                graph.add(triple)
            self.belief_base.merge_graph(graph, target="workbench")

    def link_concepts(self, source_uri: str, predicate: str, target_uri: str) -> None:
        graph = Graph()
        graph.bind("fin", FIN)
        graph.bind("ex", EX)
        graph.add((URIRef(source_uri), self.resolve_control_predicate(predicate), URIRef(target_uri)))
        self.belief_base.merge_graph(graph, target="workbench")

    def cascade_retraction(self, uri: str) -> None:
        self.belief_base.update(
            f"""
            PREFIX fin: <{FIN}>
            DELETE {{
                ?w ?wp ?wo .
                ?owner ?link ?w .
            }}
            WHERE {{
                ?w a fin:EpistemicWarrant ;
                   fin:connectsHypothesis <{uri}> ;
                   ?wp ?wo .
                OPTIONAL {{ ?owner ?link ?w }}
            }}
            """,
            target="workbench",
        )

    def list_concepts(self, concept_type: str, status: str | None = None) -> list[dict]:
        spec = REGISTRY.get(concept_type)
        status_filter = f'?uri <{FIN.status}> "{status}" .' if status else ""
        query = f"""
        PREFIX fin: <{FIN}>
        SELECT ?uri ?status ?content ?description WHERE {{
            ?uri a {spec.rdf_class} .
            OPTIONAL {{ ?uri fin:status ?status }}
            OPTIONAL {{ ?uri fin:content ?content }}
            OPTIONAL {{ ?uri fin:description ?description }}
            {status_filter}
        }}
        """
        return self.belief_base.select(query, target="workbench")

    def record_invariant_violation(self, concept_uri: str, rule: str, detail: str) -> None:
        violation_uri = EX[f"InvariantViolation_{self.session_id}_{uuid.uuid4().hex[:8]}"]
        graph = Graph()
        graph.bind("ex", EX)
        graph.add((violation_uri, RDF.type, EX.InvariantViolation))
        graph.add((violation_uri, EX.forConcept, URIRef(concept_uri)))
        graph.add((violation_uri, EX.rule, Literal(rule)))
        graph.add((violation_uri, EX.detail, Literal(detail)))
        graph.add((violation_uri, FIN.createdAt, Literal(datetime.now(timezone.utc).isoformat(), datatype=XSD.dateTime)))
        self.belief_base.merge_graph(graph, target="workbench")

    def clear_invariant_violations(self) -> None:
        self.belief_base.update(
            f"""
            PREFIX ex: <{EX}>
            DELETE {{ ?v ?p ?o }}
            WHERE {{
              ?v a ex:InvariantViolation ;
                 ?p ?o .
            }}
            """,
            target="workbench",
        )

    def append_execution_step(self, operator_id: str) -> None:
        """Appends an executed operator ID to the execution log in workbench."""
        if not operator_id:
            return
        context_uri = EX[f"DeliberativeContext_{self.session_id}"]
        step_uri = EX[f"ExecStep_{self.session_id}_{uuid.uuid4().hex[:8]}"]

        g = Graph()
        g.bind("ex", EX)
        g.bind("fin", FIN)
        g.add((step_uri, RDF.type, EX.ExecutionStep))
        g.add((step_uri, EX.operatorId, Literal(str(operator_id))))
        g.add((step_uri, EX.stepIndex, Literal(self._next_step_index(), datatype=XSD.integer)))
        g.add((step_uri, FIN.createdAt, Literal(datetime.now(timezone.utc).isoformat(), datatype=XSD.dateTime)))
        g.add((context_uri, EX.hasExecutionStep, step_uri))
        self.belief_base.merge_graph(g, target="workbench")

    def _create_agent_response(self, attributes: dict) -> str:
        response_uri = EX[f"AgentResponse_{self.session_id}_{uuid.uuid4().hex[:8]}"]
        session_uri = self.belief_base.get_session_uri()
        graph = Graph()
        graph.bind("ex", EX)
        graph.bind("fin", FIN)
        graph.add((response_uri, RDF.type, FIN.AgentResponse))
        graph.add((response_uri, FIN.answerContent, Literal(str(attributes.get("content", "")))))
        graph.add((response_uri, FIN.answerStatus, Literal(str(attributes.get("status", "Delivered")))))
        graph.add((response_uri, FIN.responseType, Literal(str(attributes.get("response_type", "DirectAnswer")))))
        graph.add((session_uri, EX.hasAnswer, response_uri))
        self.belief_base.update(f"DELETE WHERE {{ <{session_uri}> <{EX.hasAnswer}> ?old . }}", target="world")
        self.belief_base.merge_graph(graph, target="world")
        return str(response_uri)

    def _build_concept_graph(self, concept_type: str, uri: URIRef, attributes: dict) -> Graph:
        return self.build_concept_graph(concept_type, uri, attributes, target_graph="workbench")

    def build_concept_graph(self, concept_type: str, uri: URIRef, attributes: dict, target_graph: str) -> Graph:
        spec = REGISTRY.get(concept_type)
        graph = Graph()
        graph.bind("fin", FIN)
        graph.bind("ex", EX)
        graph.add((uri, RDF.type, self._resolve_prefixed_uri(spec.rdf_class)))
        if concept_type == "EpistemicSubQuestion":
            graph.add((uri, RDF.type, FIN.EpistemicQuestion))
        graph.add((uri, FIN.createdAt, Literal(datetime.now(timezone.utc).isoformat(), datatype=XSD.dateTime)))
        for key, value in attributes.items():
            if value is None:
                continue
            predicate = self._attribute_predicate(key)
            if isinstance(value, str) and (value.startswith("http://") or value.startswith("https://") or value.startswith("internal://")) and key == "source":
                graph.add((uri, predicate, URIRef(value)))
                continue
            graph.add((uri, predicate, self._to_rdf_literal(value)))
        if concept_type == "AgentResponse":
            session_uri = self.belief_base.get_session_uri()
            graph.add((session_uri, EX.hasAnswer, uri))
        return graph

    def _attribute_predicate(self, key: str) -> URIRef:
        mapping = {
            "content": FIN.content,
            "description": FIN.description,
            "status": FIN.status,
            "strength": FIN.strength,
            "criticality": FIN.criticality,
            "severity": FIN.severity,
            "defeasible": FIN.defeasible,
            "origin": FIN.origin,
            "modality": FIN.modality,
            "rule": FIN.rule,
            "domain": FIN.domain,
            "questionType": FIN.questionType,
            "confidence": FIN.confidence,
            "source": FIN.sourceUrl,
            "coverageDelta": FIN.coverageDelta,
            "relevance": FIN.relevance,
            "priority": EX.priority,
            "rationale": EX.rationale,
            "resolution": FIN.conflictResolution,
            "response_type": FIN.responseType,
        }
        return mapping.get(key, EX[key])

    def _to_rdf_literal(self, value: Any):
        if isinstance(value, (Literal, URIRef)):
            return value
        if isinstance(value, bool):
            return Literal(value, datatype=XSD.boolean)
        if isinstance(value, int):
            return Literal(value, datatype=XSD.integer)
        if isinstance(value, float):
            return Literal(value, datatype=XSD.decimal)
        if isinstance(value, datetime):
            return Literal(value.isoformat(), datatype=XSD.dateTime)
        if isinstance(value, (dict, list, tuple)):
            return Literal(json.dumps(value))
        return Literal(str(value))

    def _resolve_prefixed_uri(self, value: str) -> URIRef:
        if value.startswith("fin:"):
            return FIN[value.split(":", 1)[1]]
        if value.startswith("ex:"):
            return EX[value.split(":", 1)[1]]
        return URIRef(value)

    def read_execution_history(self) -> List[str]:
        """Returns ordered list of executed operator IDs for this session."""
        context_uri = EX[f"DeliberativeContext_{self.session_id}"]
        query = f"""
            PREFIX ex: <{EX}>
            SELECT ?operator_id ?idx WHERE {{
                <{context_uri}> ex:hasExecutionStep ?step .
                ?step ex:operatorId ?operator_id ;
                      ex:stepIndex ?idx .
            }}
            ORDER BY ASC(?idx)
        """
        rows = self.belief_base.select(query, target="workbench")
        return [str(row["operator_id"]) for row in rows if row.get("operator_id")]

    def resolve_control_predicate(self, predicate: str) -> URIRef:
        meta_mapping = {
            "coverageDelta": FIN.coverageDelta,
            "confidence": FIN.confidence,
            "rationale": EX.rationale,
            "resolution": FIN.conflictResolution,
            "cascade_retraction": EX.cascadeRetraction,
        }
        if predicate in meta_mapping:
            return meta_mapping[predicate]
        if predicate.startswith("http://") or predicate.startswith("https://"):
            return URIRef(predicate)
        if ":" in predicate:
            prefix, local = predicate.split(":", 1)
            if prefix == "ex":
                return EX[local]
            if prefix == "fin":
                return FIN[local]
        return EX[predicate]

    def _resolve_control_predicate(self, predicate: str) -> URIRef:
        return self.resolve_control_predicate(predicate)

    def build_transition_metadata(self, uri: str, metadata: dict | None) -> tuple[list[tuple], list[tuple]]:
        metadata = metadata or {}
        adds: list[tuple] = []
        removes: list[tuple] = []
        for key, value in metadata.items():
            if key == "cascade_retraction":
                continue
            predicate = self.resolve_control_predicate(key)
            removes.append((URIRef(uri), predicate, None))
            adds.append((URIRef(uri), predicate, self._to_rdf_literal(value)))
        return adds, removes

    def build_cascade_retraction_removals(self, uri: str, graph: Graph, pending_adds: list[tuple] | None = None) -> list[tuple]:
        removals: list[tuple] = []
        pending_adds = pending_adds or []
        warrant_subjects = {
            subject
            for subject, predicate, obj in pending_adds
            if predicate == FIN.connectsHypothesis and str(obj) == uri
        }
        warrant_subjects.update(
            subject
            for subject in graph.subjects(FIN.connectsHypothesis, URIRef(uri))
            if (subject, RDF.type, FIN.EpistemicWarrant) in graph
        )
        for warrant_uri in warrant_subjects:
            removals.append((None, None, warrant_uri))
            for triple in graph.triples((warrant_uri, None, None)):
                removals.append(triple)
        return removals

    def uri_exists(self, uri: str, graph: Graph | None = None) -> bool:
        candidate = URIRef(uri)
        target_graph = graph or self.belief_base.workbench_graph
        return any(target_graph.triples((candidate, None, None)))

    def concept_type_from_rdf_class(self, rdf_class: str) -> str | None:
        for spec in REGISTRY.iter_specs():
            resolved = str(self._resolve_prefixed_uri(spec.rdf_class))
            if resolved == rdf_class:
                return spec.type_id
        return None

    def validate_attribute_types(self, concept_type: str, attributes: dict) -> None:
        spec = REGISTRY.get(concept_type)
        known_attributes = set(spec.required_attributes) | set(spec.optional_attributes)
        bool_fields = {"defeasible"}
        float_fields = {"strength", "confidence", "coverageDelta", "relevance", "priority"}

        for key, value in attributes.items():
            if key not in known_attributes and concept_type != "AgentResponse":
                raise ValueError(f"Unknown attribute '{key}' for {concept_type}")
            if key in bool_fields and not isinstance(value, bool):
                raise ValueError(f"Attribute '{key}' for {concept_type} must be boolean")
            if key in float_fields and not isinstance(value, (int, float)):
                raise ValueError(f"Attribute '{key}' for {concept_type} must be numeric")

    def record_rejection(self, proposal) -> str:
        rejection_uri = EX[f"RejectedProposal_{self.session_id}_{uuid.uuid4().hex[:8]}"]
        graph = Graph()
        graph.bind("ex", EX)
        graph.bind("fin", FIN)
        graph.add((rejection_uri, RDF.type, EX.RejectedProposal))
        graph.add((rejection_uri, EX.operatorId, Literal(str(proposal.operator_id))))
        graph.add((rejection_uri, EX.rejectionPhase, Literal(str(proposal.phase))))
        graph.add((rejection_uri, EX.rejectionReason, Literal(str(proposal.reason))))
        graph.add((rejection_uri, FIN.createdAt, Literal(str(proposal.created_at), datatype=XSD.dateTime)))
        if getattr(proposal, "failed_effect_index", None) is not None:
            graph.add((rejection_uri, EX.failedEffectIndex, Literal(int(proposal.failed_effect_index), datatype=XSD.integer)))
        if getattr(proposal, "details", None):
            graph.add((rejection_uri, EX.details, Literal(json.dumps(proposal.details, ensure_ascii=False))))
        self.belief_base.merge_graph(graph, target="workbench")
        return str(rejection_uri)

    def _next_step_index(self) -> int:
        context_uri = EX[f"DeliberativeContext_{self.session_id}"]
        query = f"""
            PREFIX ex: <{EX}>
            SELECT (MAX(?idx) AS ?max_idx) WHERE {{
                <{context_uri}> ex:hasExecutionStep ?step .
                ?step ex:stepIndex ?idx .
            }}
        """
        rows = self.belief_base.select(query, target="workbench")
        if not rows:
            return 0
        raw = rows[0].get("max_idx")
        if raw in (None, ""):
            return 0
        try:
            return int(float(str(raw))) + 1
        except Exception:
            return 0

