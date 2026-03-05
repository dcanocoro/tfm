# memory/belief.py
import os
import pathlib
from rdflib import Graph, Literal, RDF, URIRef, Namespace
from rdflib.namespace import OWL, RDFS, XSD
import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

EX = Namespace("http://fin-agent.org/memory/")
USER = Namespace("http://fin-agent.org/user/")

class BeliefBase:
    def __init__(self, session_id: str = "default", tbox_file: str = "app/agent/symbolic/ontology_v0.ttl"):
        self.session_id = session_id
        
        # Define file paths
        self.tbox_file = self._resolve_tbox_path(tbox_file)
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
            self.tbox_graph.parse(self.tbox_file, format="turtle")
            logger.info(f"Loaded TBox from {self.tbox_file}")
        except Exception as e:
            logger.warning(f"Could not load TBox '{self.tbox_file}': {e}")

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

    def _resolve_tbox_path(self, configured_path: str) -> str:
        candidate_paths = []
        if configured_path:
            candidate_paths.append(pathlib.Path(configured_path))
        # Preferred current layout in this repository.
        candidate_paths.append(pathlib.Path("app/agent/symbolic/ontology_ops/ontology_v0.ttl"))
        # Legacy location (kept for backwards compatibility).
        candidate_paths.append(pathlib.Path("app/agent/symbolic/ontology_v0.ttl"))

        base_dir = pathlib.Path(__file__).resolve().parents[3]
        resolved_candidates = []
        for candidate in candidate_paths:
            resolved_candidates.append(candidate)
            if not candidate.is_absolute():
                resolved_candidates.append((base_dir / candidate).resolve())

        for path in resolved_candidates:
            if path.exists():
                return str(path)

        # Keep original behavior when none exist; parser will log the failure path.
        return str(candidate_paths[0]) if candidate_paths else configured_path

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
        # Note: rdflib 'magic' union is inefficient for large graphs but fine for Phase 1.
        # Ideally: use ConjunctiveGraph or Dataset.
        # For now, we simulate union by creating a new graph on demand or chaining queries?
        # Creating a combined graph is expensive every time.
        # Lightweight approach for Phase 1: create a fresh graph and bind it to memory (read-only)
        # Or use + operator (creates new graph).
        # Better: use 'operator union' via rdflib ConjunctiveGraph or simply merging for the query.
        
        # To avoid performance hit on every query, let's just make a composite graph 
        # that includes triples from all 3. 
        # WARNING: This is slow if graphs are big. Phase 1 assumes small graphs.
        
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
