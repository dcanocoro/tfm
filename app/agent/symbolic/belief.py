# memory/belief.py
from __future__ import annotations

import os
import pathlib
from collections.abc import Iterable
from rdflib import Graph, Literal, RDF, URIRef, Namespace
from rdflib.namespace import OWL, RDFS, XSD
import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

EX = Namespace("http://fin-agent.org/memory/")
USER = Namespace("http://fin-agent.org/user/")

class BeliefBase:
    def __init__(
        self,
        session_id: str = "default",
        tbox_file: str | None = None,
        tbox_files: list[str] | None = None,
    ):
        self.session_id = session_id

        configured_files: list[str] = []
        if tbox_files:
            configured_files.extend(str(item) for item in tbox_files if item)
        elif tbox_file:
            configured_files.append(str(tbox_file))
        else:
            configured_files.extend(
                [
                    "app/agent/symbolic/ontology_ops/ontology_v0.ttl",
                    "app/agent/symbolic/ontology_ops/ontology_epistemic.ttl",
                ]
            )

        # Define file paths
        self.tbox_files = self._resolve_tbox_paths(configured_files)
        _ttl_dir = pathlib.Path(os.getenv("TTL_OUTPUT_DIR", "data/memory")).resolve()
        _ttl_dir.mkdir(parents=True, exist_ok=True)
        self.world_file = (_ttl_dir / f"world_{session_id}.ttl").resolve().as_posix()
        self.workbench_file = (_ttl_dir / f"workbench_{session_id}.ttl").resolve().as_posix()
        
        # Initialize graphs
        self.tbox_graph = Graph()
        self.world_graph = Graph()
        self.workbench_graph = Graph()

        # 1) Load TBox (schema)
        try:
            for tbox_path in self.tbox_files:
                self.tbox_graph.parse(tbox_path, format="turtle")
            logger.info("Loaded TBox files: %s", self.tbox_files)
        except Exception as e:
            logger.warning("Could not load TBox files %s: %s", self.tbox_files, e)

        # 2) Load World ABox
        try:
            self._parse_local_turtle(self.world_graph, self.world_file)
            logger.info(f"Loaded World Graph from {self.world_file}")
        except FileNotFoundError:
            logger.warning(f"World file {self.world_file} not found. Starting fresh.")
        except Exception as e:
            logger.error(f"Failed to load World Graph: {e}")

        # 3) Load Workbench ABox
        try:
            self._parse_local_turtle(self.workbench_graph, self.workbench_file)
            logger.info(f"Loaded Workbench Graph from {self.workbench_file}")
        except FileNotFoundError:
            logger.warning(f"Workbench file {self.workbench_file} not found. Starting fresh.")
        except Exception as e:
            logger.error(f"Failed to load Workbench Graph: {e}")

        # Bind prefixes for all graphs
        self._bind_prefixes(self.tbox_graph)
        self._bind_prefixes(self.world_graph)
        self._bind_prefixes(self.workbench_graph)

        # 4) Ensure session root (in World usually, or Workbench? Guide says World/Union default)
        # We'll put persistent session root in World.
        self._ensure_session_root()

    def _bind_prefixes(self, g: Graph):
        g.bind("ex", EX)
        g.bind("user", USER)
        g.bind("owl", OWL)
        g.bind("rdfs", RDFS)
        g.bind("xsd", XSD)

    def _resolve_tbox_paths(self, configured_paths: Iterable[str]) -> list[str]:
        configured = [path for path in configured_paths if path]
        candidate_paths = []
        for configured_path in configured:
            candidate_paths.append(pathlib.Path(configured_path))
        if not configured:
            candidate_paths.extend(
                [
                    pathlib.Path("app/agent/symbolic/ontology_ops/ontology_v0.ttl"),
                    pathlib.Path("app/agent/symbolic/ontology_ops/ontology_epistemic.ttl"),
                    pathlib.Path("app/agent/symbolic/ontology_v0.ttl"),
                ]
            )

        base_dir = pathlib.Path(__file__).resolve().parents[3]
        resolved_candidates: list[pathlib.Path] = []
        for candidate in candidate_paths:
            resolved_candidates.append(candidate)
            if not candidate.is_absolute():
                resolved_candidates.append((base_dir / candidate).resolve())

        resolved_files: list[str] = []
        for path in resolved_candidates:
            if path.exists():
                normalized = str(path)
                if normalized not in resolved_files:
                    resolved_files.append(normalized)

        if resolved_files:
            return resolved_files

        return [str(candidate_paths[0])] if candidate_paths else []

    def _parse_local_turtle(self, graph: Graph, file_path: str) -> None:
        path = pathlib.Path(file_path)
        if not path.exists():
            raise FileNotFoundError(file_path)
        graph.parse(path.as_uri(), format="turtle")

    def get_session_uri(self) -> URIRef:
        return EX[f"Session_{self.session_id}"]

    def _ensure_session_root(self) -> None:
        s = self.get_session_uri()
        # Check in World Graph
        if (s, RDF.type, EX.Session) not in self.world_graph:
            self.world_graph.add((s, RDF.type, EX.Session))
            # Link stable user (optional)
            self.world_graph.add((s, EX.hasUser, USER.Alex))
            self.save()
            logger.info("Created session root in World", extra={"session": str(s)})

    def save(self):
        """Persists the World and Workbench graphs to their respective files."""
        try:
            self.world_graph.serialize(destination=self.world_file, format="turtle")
            self.workbench_graph.serialize(destination=self.workbench_file, format="turtle")
        except Exception as e:
            logger.error(f"Failed to save BeliefBase graphs: {e}")

    def _get_target_graph(self, target: str) -> Graph:
        if target == "world":
            return self.world_graph
        elif target == "workbench":
            return self.workbench_graph
        elif target == "union":
            return self.get_union_graph()
        elif target == "tbox":
            return self.tbox_graph
        else:
            logger.warning(f"Unknown target '{target}', defaulting to Union query.")
            return self.get_union_graph()
            
    def get_union_graph(self) -> Graph:
        """Returns a read-only union of TBox + World + Workbench."""
        union_g = Graph()
        union_g += self.tbox_graph
        union_g += self.world_graph
        union_g += self.workbench_graph
        self._bind_prefixes(union_g)
        return union_g

    def ask(self, sparql_query: str, target: str = "union") -> bool:
        try:
            g = self._get_target_graph(target)
            res = g.query(sparql_query)
            return bool(res.askAnswer)
        except Exception as e:
            logger.error(f"SPARQL ASK failed (target={target}): {e}")
            return False

    def select(
        self,
        sparql_query: str,
        target: str = "union",
        preferred_target: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        try:
            def _run_select(graph_target: str) -> List[Dict[str, Any]]:
                g = self._get_target_graph(graph_target)
                res = g.query(sparql_query)
                rows: List[Dict[str, Any]] = []
                for row in res:
                    row_dict = {}
                    if hasattr(res, "vars"):
                        for var in res.vars:
                            val = row[var]
                            row_dict[str(var)] = str(val) if val is not None else None
                    rows.append(row_dict)
                return rows

            if target == "union" and preferred_target in {"world", "workbench", "tbox"}:
                preferred_rows = _run_select(preferred_target)
                if preferred_rows:
                    return preferred_rows
            return _run_select(target)
        except Exception as e:
            logger.error(f"SPARQL SELECT failed (target={target}): {e}")
            return []

    def count(self, sparql_select_with_count: str, target: str = "workbench") -> int:
        rows = self.select(sparql_select_with_count, target=target)
        if not rows:
            return 0
        first_row = rows[0]
        if not first_row:
            return 0
        raw = next(iter(first_row.values()), 0)
        try:
            return int(float(str(raw)))
        except Exception:
            return 0

    def select_one(self, sparql_query: str, variable: str, target: str = "workbench") -> str | None:
        rows = self.select(sparql_query, target=target)
        if not rows:
            return None
        value = rows[0].get(variable)
        return str(value) if value is not None else None

    # ✅ For SemanticRetriever compatibility
    def execute_sparql(self, sparql_query: str, target: str = "union") -> str:
        """Executes ASK/SELECT and returns a JSON-ish string."""
        q = sparql_query.strip().upper()
        try:
            if q.startswith("ASK"):
                return str(self.ask(sparql_query, target=target))
            # Default SELECT
            rows = self.select(sparql_query, target=target)
            import json
            return json.dumps(rows, ensure_ascii=False)
        except Exception as e:
            logger.error(f"execute_sparql failed: {e}")
            return f"SPARQL error: {e}"

    def update(self, sparql_update: str, target: str = "world") -> None:
        """Executes a SPARQL UPDATE (INSERT/DELETE). Target defaults to World."""
        if target == "union":
            logger.error("Cannot perform UPDATE on 'union' target. Specify 'world' or 'workbench'.")
            return

        try:
            g = self._get_target_graph(target)
            g.update(sparql_update)
            self.save()
            logger.info(f"SPARQL Update executed successfully on {target}.")
        except Exception as e:
            logger.error(f"SPARQL Update failed on {target}: {e}")
            raise

    def merge_graph(self, incoming_graph: Graph, target: str = "world") -> None:
        if target == "union":
             logger.error("Cannot perform MERGE on 'union' target. Specify 'world' or 'workbench'.")
             return
             
        try:
            g = self._get_target_graph(target)
            count = 0
            for s, p, o in incoming_graph:
                g.add((s, p, o))
                count += 1
            logger.info(f"BeliefBase merged {count} new triples into {target}.")
            self.save()
        except Exception as e:
            logger.error(f"BeliefBase MERGE failed on {target}: {e}")
            raise

    def apply_patch(self, patch, target: str = "workbench"):
        if target == "union":
            raise ValueError("Cannot apply patch to 'union' target.")

        from app.agent.symbolic.planning.heuristics import HeuristicFunction

        heuristic = HeuristicFunction()
        before_value = None
        if target == "workbench":
            before_value = heuristic.evaluate(self).value

        try:
            g = self._get_target_graph(target)
            for s, p, o in patch.triples_to_remove:
                g.remove((s, p, o))
            for s, p, o in patch.triples_to_add:
                g.add((s, p, o))

            if target == "workbench":
                after_value = heuristic.evaluate(self).value
                patch.h_delta_actual = float(after_value - before_value)
            else:
                patch.h_delta_actual = 0.0

            self.save()
            return patch
        except Exception:
            logger.exception("BeliefBase patch apply failed on %s", target)
            raise

    def get_schema_summary(self) -> str:
        # Schema comes primarily from TBox, maybe we check World for dynamically added types?
        # For precision, let's use TBox + World types.
        summary_lines = ["Ontology Schema Summary:"]
        
        # Use simple union of TBox and World for schema discovery
        schema_g = self.tbox_graph + self.world_graph
        
        classes = set()
        for s, p, o in schema_g.triples((None, RDF.type, OWL.Class)):
            classes.add(self._format_uri(s, schema_g))
        if classes:
            summary_lines.append(f"Classes: {', '.join(sorted(classes))}")

        # Optional: list properties too (very useful for SPARQL gen)
        props = set()
        for s, p, o in schema_g.triples((None, RDF.type, OWL.ObjectProperty)):
            props.add(self._format_uri(s, schema_g))
        for s, p, o in schema_g.triples((None, RDF.type, OWL.DatatypeProperty)):
            props.add(self._format_uri(s, schema_g))
        if props:
            summary_lines.append(f"Properties: {', '.join(sorted(props))}")

        return "\n".join(summary_lines)

    def _format_uri(self, uri, graph: Graph) -> str:
        try:
            qname = graph.namespace_manager.compute_qname(uri)
            return f"{qname[0]}:{qname[2]}"
        except Exception:
            return str(uri)
