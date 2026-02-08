# memory/belief.py
from rdflib import Graph, Literal, RDF, URIRef, Namespace
from rdflib.namespace import OWL, RDFS, XSD
import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

EX = Namespace("http://fin-agent.org/memory/")
USER = Namespace("http://fin-agent.org/user/")

class BeliefBase:
    def __init__(self, session_id: str = "default", tbox_file: str = "app/agent/planning/ontology_v0.ttl"):
        self.session_id = session_id
        self.source_file = f"memory_{session_id}.ttl"
        self.graph = Graph()

        # Bind prefixes early
        self.graph.bind("ex", EX)
        self.graph.bind("user", USER)
        self.graph.bind("owl", OWL)
        self.graph.bind("rdfs", RDFS)
        self.graph.bind("xsd", XSD)

        # 1) Load TBox (schema)
        try:
            self.graph.parse(tbox_file, format="turtle")
            logger.info(f"Loaded TBox from {tbox_file}")
        except Exception as e:
            logger.warning(f"Could not load TBox '{tbox_file}': {e}")

        # 2) Load session ABox
        try:
            self.graph.parse(self.source_file, format="turtle")
            logger.info(f"Loaded BeliefBase from {self.source_file}")
        except FileNotFoundError:
            logger.warning(f"BeliefBase source {self.source_file} not found. Starting fresh.")
        except Exception as e:
            logger.error(f"Failed to load BeliefBase: {e}")

        # 3) Ensure session root exists
        self._ensure_session_root()

    def get_session_uri(self) -> URIRef:
        return EX[f"Session_{self.session_id}"]

    def _ensure_session_root(self) -> None:
        s = self.get_session_uri()
        if (s, RDF.type, EX.Session) not in self.graph:
            self.graph.add((s, RDF.type, EX.Session))
            # Link stable user (optional)
            self.graph.add((s, EX.hasUser, USER.Alex))
            self.save()
            logger.info("Created session root", extra={"session": str(s)})

    def save(self):
        try:
            self.graph.serialize(destination=self.source_file, format="turtle")
        except Exception as e:
            logger.error(f"Failed to save BeliefBase: {e}")

    def ask(self, sparql_query: str) -> bool:
        try:
            res = self.graph.query(sparql_query)
            return bool(res.askAnswer)
        except Exception as e:
            logger.error(f"SPARQL ASK failed: {e}")
            return False

    def select(self, sparql_query: str) -> List[Dict[str, Any]]:
        try:
            res = self.graph.query(sparql_query)
            results = []
            for row in res:
                row_dict = {}
                if hasattr(res, "vars"):
                    for var in res.vars:
                        val = row[var]
                        row_dict[str(var)] = str(val) if val is not None else None
                results.append(row_dict)
            return results
        except Exception as e:
            logger.error(f"SPARQL SELECT failed: {e}")
            return []

    # ✅ For SemanticRetriever compatibility
    def execute_sparql(self, sparql_query: str) -> str:
        """Executes ASK/SELECT and returns a JSON-ish string."""
        q = sparql_query.strip().upper()
        try:
            if q.startswith("ASK"):
                return str(self.ask(sparql_query))
            # Default SELECT
            rows = self.select(sparql_query)
            import json
            return json.dumps(rows, ensure_ascii=False)
        except Exception as e:
            logger.error(f"execute_sparql failed: {e}")
            return f"SPARQL error: {e}"

    def update(self, sparql_update: str) -> None:
        """Executes a SPARQL UPDATE (INSERT/DELETE)."""
        try:
            self.graph.update(sparql_update)
            self.save()
            logger.info("SPARQL Update executed successfully.")
        except Exception as e:
            logger.error(f"SPARQL Update failed: {e}")
            raise


    def merge_graph(self, incoming_graph: Graph) -> None:
        try:
            count = 0
            for s, p, o in incoming_graph:
                self.graph.add((s, p, o))
                count += 1
            logger.info(f"BeliefBase merged {count} new triples safely.")
            self.save()
        except Exception as e:
            logger.error(f"BeliefBase MERGE failed: {e}")
            raise

    def get_schema_summary(self) -> str:
        summary_lines = ["Ontology Schema Summary:"]
        classes = set()
        for s, p, o in self.graph.triples((None, RDF.type, OWL.Class)):
            classes.add(self._format_uri(s))
        if classes:
            summary_lines.append(f"Classes: {', '.join(sorted(classes))}")

        # Optional: list properties too (very useful for SPARQL gen)
        props = set()
        for s, p, o in self.graph.triples((None, RDF.type, OWL.ObjectProperty)):
            props.add(self._format_uri(s))
        for s, p, o in self.graph.triples((None, RDF.type, OWL.DatatypeProperty)):
            props.add(self._format_uri(s))
        if props:
            summary_lines.append(f"Properties: {', '.join(sorted(props))}")

        return "\n".join(summary_lines)

    def _format_uri(self, uri) -> str:
        try:
            qname = self.graph.namespace_manager.compute_qname(uri)
            return f"{qname[0]}:{qname[2]}"
        except Exception:
            return str(uri)
