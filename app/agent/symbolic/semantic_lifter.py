"""
semantic_lifter.py — Semantic Lifting Engine
=============================================
Transforms canonical JSON output from tools into RDF graphs, guided entirely
by declarative ``GraphTemplate`` / ``CrossReferenceRule`` specs.

Pipeline
--------
  Phase A  normalize(raw_str)              -> canonical Python object (dict | list)
  Phase B  lift(canonical_data, tpl, rid)  -> rdflib.Graph (NOT yet merged)

The produced Graph must be merged into the BeliefBase by the caller
(SemanticExecutor).  This module is intentionally side-effect free with
respect to the knowledge store.
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from rdflib import Graph, Literal, RDF, URIRef
from rdflib.namespace import XSD, RDFS

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.namespaces import EX, FIN, USER
from app.agent.symbolic.ontology import CrossReferenceRule, GraphTemplate, LiftingRule

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Module-level helpers (pure functions — no I/O, no side effects)
# ---------------------------------------------------------------------------

def _to_uri(qname: str) -> URIRef:
    """Resolves a compact qname to a full ``URIRef``.

    Supported prefixes: ``fin``, ``ex``, ``user``, ``rdfs``, ``rdf``, ``xsd``.
    Anything else is treated as a full URI.
    """
    prefix, _, local = qname.partition(":")
    if not local:
        return URIRef(qname)
    _NS = {"fin": FIN, "ex": EX, "user": USER, "rdfs": RDFS, "rdf": RDF, "xsd": XSD}
    ns = _NS.get(prefix)
    return ns[local] if ns else URIRef(qname)


def _cast_literal(value: Any, data_type: str) -> Literal:
    """Casts a Python value to a typed RDF ``Literal``.

    Falls back to ``xsd:string`` on conversion errors so the pipeline never
    drops a value silently.
    """
    try:
        if data_type == "decimal":
            return Literal(float(value), datatype=XSD.decimal)
        if data_type == "integer":
            return Literal(int(value), datatype=XSD.integer)
        if data_type == "boolean":
            return Literal(bool(value), datatype=XSD.boolean)
        if data_type == "datetime":
            return Literal(str(value), datatype=XSD.dateTime)
        return Literal(str(value), datatype=XSD.string)
    except (ValueError, TypeError) as exc:
        logger.warning(
            "Cast failed for value=%r dtype=%s: %s — falling back to xsd:string",
            value, data_type, exc,
        )
        return Literal(str(value))


# ---------------------------------------------------------------------------
# SemanticLifter
# ---------------------------------------------------------------------------

class SemanticLifter:
    """Semantic Lifting Engine: canonical JSON → RDF Graph.

    Design principles
    -----------------
    * **Data-driven** – no hardcoded entity-type checks (no ``if "Strategy" in …``).
    * **Declarative** – all linking rules live in ``GraphTemplate`` and
      ``CrossReferenceRule`` instances defined in the ontology module.
    * **Composable** – nested objects are handled via recursion, following the
      ``nested_objects`` dict on each ``GraphTemplate``.
    * **Side-effect free** – reads from ``BeliefBase`` for cross-reference
      resolution but never writes to it.  The caller is responsible for merging
      the returned graph.

    Lifting steps (``_build_entity``)
    ----------------------------------
    1. ``rdf:type`` assertion.
    2. Parent link (nested-object case).
    3. Attribute mapping with datatype casting (``LiftingRule``).
    4. Cross-reference resolution (``CrossReferenceRule``).
    5. Session anchoring (``session_link_predicate``).
    6. WorkingSet linking (``workingset_link``).
    7. Nested-object recursion (``nested_objects``).
    """

    def __init__(self, belief_base: BeliefBase) -> None:
        self.belief_base = belief_base

    # ------------------------------------------------------------------
    # Phase A — Normalize
    # ------------------------------------------------------------------

    def normalize(self, raw_str: str) -> Any:
        """Converts raw tool output to canonical Python objects.

        Strategy:
          1. Try JSON parse → returns a ``dict`` or ``list``.
          2. Fall back to ``{"content": raw_str}``.
        """
        try:
            return json.loads(raw_str)
        except (json.JSONDecodeError, TypeError):
            return {"content": raw_str}

    # ------------------------------------------------------------------
    # Phase B — Lift
    # ------------------------------------------------------------------

    def lift(
        self,
        canonical_data: Any,
        template: GraphTemplate,
        run_id: str,
        extraction_mode: str = "none",
    ) -> Graph:
        """Builds an RDF Graph from canonical data following a ``GraphTemplate``.

        Args:
            canonical_data: Normalised tool output — a ``dict`` or ``list[dict]``.
            template:        Declarative mapping configuration.
            run_id:          Short identifier for this execution run, used in URI
                             minting to avoid collisions across operator invocations.
            extraction_mode: The operator's extraction mode, used to set
                             ``fin:isSynthetic`` in provenance.

        Returns:
            A new ``rdflib.Graph`` containing all produced triples.
            The graph is **not** merged into the ``BeliefBase`` here.
        """
        g = Graph()
        g.bind("fin", FIN)
        g.bind("ex", EX)
        g.bind("user", USER)

        items: List[Any] = canonical_data if isinstance(canonical_data, list) else [canonical_data]

        for item in items:
            if not isinstance(item, dict):
                logger.warning("Skipping non-dict item in canonical data: %s", type(item).__name__)
                continue
            entity_uri = self._mint_uri(item, template, run_id)
            self._build_entity(g, entity_uri, item, template, run_id, parent_uri=None)
            # Provenance (only for root entities)
            if template.auto_provenance:
                self._add_provenance(g, entity_uri, item, extraction_mode)

        return g

    # ------------------------------------------------------------------
    # Internal — URI minting
    # ------------------------------------------------------------------

    def _mint_uri(self, item: Dict, template: GraphTemplate, run_id: str) -> URIRef:
        """Creates a URI for an entity.

        If ``template.id_strategy == 'stable'``, the URI omits ``run_id`` so
        repeated runs produce the same URI for the same logical entity
        (deduplication).  Otherwise (``'run'``), the current behaviour with
        ``run_id`` is used.
        """
        class_name = template.root_class.split(":")[-1]
        stable = template.id_strategy == "stable"

        for field in template.id_fields:
            val = item.get(field)
            if val is not None:
                safe = str(val).replace(" ", "_").replace("/", "_")
                if stable:
                    return EX[f"{class_name}_{safe}"]
                return EX[f"{class_name}_{run_id}_{safe}"]

        if stable:
            return EX[f"{class_name}_{uuid.uuid4().hex[:8]}"]
        return EX[f"{class_name}_{run_id}_{uuid.uuid4().hex[:8]}"]

    # ------------------------------------------------------------------
    # Internal — recursive entity builder
    # ------------------------------------------------------------------

    def _build_entity(
        self,
        g: Graph,
        entity_uri: URIRef,
        item: Dict,
        template: GraphTemplate,
        run_id: str,
        parent_uri: Optional[URIRef],
    ) -> None:
        """Adds all triples for a single entity to *g*.

        Follows the seven-step lifting pipeline described in the class docstring.
        """
        # Step 1 — rdf:type
        g.add((entity_uri, RDF.type, _to_uri(template.root_class)))

        # Step 2 — parent link (nested objects only)
        if parent_uri is not None and template.parent_relation_predicate:
            g.add((parent_uri, _to_uri(template.parent_relation_predicate), entity_uri))

        # Step 3 — attribute mapping
        # ``mapped`` collects {ontology_predicate: raw_value} for cross-ref lookup.
        mapped: Dict[str, Any] = {}
        for rule in template.attributes:
            raw_val = item.get(rule.json_path)
            if raw_val is not None:
                if rule.value_kind == "entity_ref" and rule.entity_class:
                    # ObjectProperty: mint URI for the referenced entity
                    ref_safe = str(raw_val).replace(" ", "_").replace("/", "_")
                    ref_class = rule.entity_class.split(":")[-1]
                    ref_uri = EX[f"{ref_class}_{ref_safe}"]
                    g.add((entity_uri, _to_uri(rule.ontology_predicate), ref_uri))
                    g.add((ref_uri, RDF.type, _to_uri(rule.entity_class)))
                    g.add((ref_uri, RDFS.label, Literal(str(raw_val))))
                else:
                    # DatatypeProperty: literal (current behaviour)
                    g.add((entity_uri, _to_uri(rule.ontology_predicate), _cast_literal(raw_val, rule.data_type)))
                mapped[rule.ontology_predicate] = raw_val

        # Step 4 — cross-reference resolution
        for xref in template.cross_references:
            trigger_val = mapped.get(xref.source_predicate)
            if trigger_val is None:
                continue
            existing = self._resolve_cross_reference(
                xref.lookup_class,
                xref.lookup_predicate,
                str(trigger_val),
                xref.target_graph,
            )
            if existing:
                g.add((entity_uri, _to_uri(xref.link_predicate), existing))
                logger.debug(
                    "Cross-ref resolved: <%s> --%s--> <%s>",
                    entity_uri, xref.link_predicate, existing,
                )
            else:
                logger.debug(
                    "Cross-ref: no %s found with %s='%s'",
                    xref.lookup_class, xref.lookup_predicate, trigger_val,
                )

        # Step 5 — session anchoring
        if template.session_link_predicate:
            session_uri = self.belief_base.get_session_uri()
            g.add((session_uri, _to_uri(template.session_link_predicate), entity_uri))

        # Step 6 — WorkingSet linking
        if template.workingset_link:
            ws_uri = self._resolve_workingset_uri()
            if ws_uri:
                g.add((URIRef(ws_uri), FIN.includes, entity_uri))
                logger.debug("Linked <%s> to WorkingSet <%s>", entity_uri, ws_uri)
            else:
                logger.warning(
                    "workingset_link=True but no active WorkingSet found for entity <%s>", entity_uri
                )

        # Step 7 — nested objects (recursive)
        for json_key, nested_tpl in template.nested_objects.items():
            nested_data = item.get(json_key)
            if nested_data is None:
                continue
            nested_items = nested_data if isinstance(nested_data, list) else [nested_data]
            for nested_item in nested_items:
                if not isinstance(nested_item, dict):
                    continue
                nested_uri = self._mint_uri(nested_item, nested_tpl, run_id)
                self._build_entity(g, nested_uri, nested_item, nested_tpl, run_id, parent_uri=entity_uri)

    # ------------------------------------------------------------------
    # Internal — BeliefBase lookups (read-only)
    # ------------------------------------------------------------------

    def _resolve_cross_reference(
        self,
        lookup_class: str,
        lookup_predicate: str,
        lookup_value: str,
        target: str = "world",
    ) -> Optional[URIRef]:
        """Queries the BeliefBase for an existing entity matching the rule.

        Uses full URIs (angle-bracket syntax) in SPARQL to avoid prefix
        declaration issues in inline queries.
        """
        class_uri = str(_to_uri(lookup_class))
        pred_uri = str(_to_uri(lookup_predicate))
        query = f"""
            SELECT ?entity WHERE {{
                ?entity a <{class_uri}> ;
                        <{pred_uri}> "{lookup_value}" .
            }} LIMIT 1
        """
        rows = self.belief_base.select(query, target=target)
        if rows and rows[0].get("entity"):
            return URIRef(rows[0]["entity"])
        return None

    def _resolve_workingset_uri(self) -> Optional[str]:
        """Returns the URI of the WorkingSet linked to the current session.

        Queries the union graph so it works regardless of which sub-graph
        holds the session → context → workingset chain.
        """
        session_uri = self.belief_base.get_session_uri()
        query = f"""
            PREFIX ex:  <{EX}>
            PREFIX fin: <{FIN}>
            SELECT ?ws WHERE {{
                <{session_uri}> ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
            }} LIMIT 1
        """
        rows = self.belief_base.select(query)  # union graph by default
        if rows and rows[0].get("ws"):
            return rows[0]["ws"]
        return None

    # ------------------------------------------------------------------
    # Internal — auto-provenance
    # ------------------------------------------------------------------

    @staticmethod
    def _add_provenance(
        g: Graph,
        entity_uri: URIRef,
        item: Dict,
        extraction_mode: str = "none",
    ) -> None:
        """Adds minimal provenance triples to an entity.

        * ``fin:createdAt`` — current UTC timestamp.
        * ``fin:confidence`` — if present in *item* and not already asserted.
        * ``fin:isSynthetic`` — ``True`` when extraction_mode != 'none'.
        """
        # createdAt
        now_iso = datetime.now(timezone.utc).isoformat()
        g.add((entity_uri, FIN.createdAt, Literal(now_iso, datatype=XSD.dateTime)))

        # confidence (only if present and not already mapped)
        conf = item.get("confidence")
        if conf is not None:
            existing = list(g.objects(entity_uri, FIN.confidence))
            if not existing:
                try:
                    g.add((entity_uri, FIN.confidence, Literal(float(conf), datatype=XSD.decimal)))
                except (ValueError, TypeError):
                    pass

        # isSynthetic flag
        if extraction_mode != "none":
            g.add((entity_uri, FIN.isSynthetic, Literal(True, datatype=XSD.boolean)))
