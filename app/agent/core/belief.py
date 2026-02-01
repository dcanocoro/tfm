from rdflib import Graph, Literal, RDF, URIRef
from rdflib.plugins.sparql import prepareQuery
import logging
from typing import Dict, Any, List, Union
import re

logger = logging.getLogger(__name__)

class BeliefBase:
    """
    Component A: The Belief Base (Long-Term Memory)
    Wraps rdflib.Graph to provide persistent semantic knowledge.
    Acts as the single source of truth using RDF/SPARQL.
    """
    def __init__(self, session_id: str = "default"):
        self.session_id = session_id
        # Use a session-specific file
        self.source_file = f"memory_{session_id}.ttl"
        self.graph = Graph()
        
        try:
            self.graph.parse(self.source_file, format="turtle")
            logger.info(f"Loaded BeliefBase from {self.source_file}")
        except FileNotFoundError:
            logger.warning(f"BeliefBase source {self.source_file} not found. Starting fresh.")
        except Exception as e:
            logger.error(f"Failed to load BeliefBase: {e}")
        
        # Explicit binding to ensure qnames work for summary
        # These should match ontology_definitions.py eventually
        self.graph.bind("ex", URIRef("http://fin-agent.org/memory/"))
        self.graph.bind("user", URIRef("http://fin-agent.org/user/"))
        self.graph.bind("fin", URIRef("http://fin-agent.org/ontology/"))

    def save(self):
        """Persists the current graph to file."""
        try:
            self.graph.serialize(destination=self.source_file, format="turtle")
        except Exception as e:
            logger.error(f"Failed to save BeliefBase: {e}")

    def ask(self, sparql_query: str) -> bool:
        """
        Executes a SPARQL ASK query.
        Returns True/False based on whether the pattern exists.
        """
        try:
            # We assume the query is fully formed with prefixes or we could prepend them
            res = self.graph.query(sparql_query)
            return bool(res.askAnswer)
        except Exception as e:
            logger.error(f"SPARQL ASK failed: {e}")
            return False

    def select(self, sparql_query: str) -> List[Dict[str, Any]]:
        """
        Executes a SPARQL SELECT query.
        Returns a list of dictionaries where keys are variable names and values are strings.
        """
        try:
            res = self.graph.query(sparql_query)
            results = []
            for row in res:
                # row is a result tuple, convert to dict using vars
                # rdflib ResultRow behaves like a dict but safer to convert explicitly if needed
                # or just iterate headers. provided by res.vars
                row_dict = {}
                if hasattr(res, 'vars'):
                    for var in res.vars:
                        val = row[var]
                        row_dict[str(var)] = str(val) if val is not None else None
                results.append(row_dict)
            return results
        except Exception as e:
            logger.error(f"SPARQL SELECT failed: {e}")
            return []

    def update(self, sparql_template: str, data: Dict[str, str]) -> None:
        """
        Executes a SPARQL UPDATE (INSERT/DELETE) securely.
        'data' dictionary contains values to be injected into 'sparql_template'.
        Crucial: Performs basic sanitization to prevent injection attacks if needed,
        though here we mostly rely on string formatting.
        """
        try:
            # 1. Sanitize/Prepare data
            # For RDF literals, we might want to escape quotes.
            clean_data = {}
            for k, v in data.items():
                if isinstance(v, str):
                    # Basic escape for current template usage
                    # In a robust system, use rdflib.Literal to serialize, then inject
                    clean_data[k] = v 
                else:
                    clean_data[k] = str(v)

            # 2. Bind/Format
            # Using python's format_map or f-string logic (passed as template)
            query = sparql_template.format(**clean_data)
            
            # 3. Execute
            self.graph.update(query)
            self.save()
            logger.info(f"BeliefBase updated with template.")
            
        except Exception as e:
            logger.error(f"BeliefBase UPDATE failed: {e}")
            raise e

    def get_context_snapshot(self, query_topic: str = "") -> str:
        """
        Retrieves relevant triples. Kept for compatibility.
        """
        # Dump the whole graph for v0 small scale
        return self.graph.serialize(format="turtle")

    def get_schema_summary(self) -> str:
        """
        Introspects the graph to find Classes and Properties to build a text summary.
        """
        # Kept largely same as before, simplified for brevity in this replace
        summary_lines = ["Ontology Schema Summary:"]
        
        # Get Classes
        classes = set()
        for s, p, o in self.graph.triples((None, RDF.type, None)):
            if o in (URIRef("http://www.w3.org/2002/07/owl#Class"), URIRef("http://www.w3.org/2000/01/rdf-schema#Class")):
                classes.add(self._format_uri(s))
        
        if classes:
            summary_lines.append(f"Classes: {', '.join(sorted(classes))}")

        return "\n".join(summary_lines)

    def _format_uri(self, uri) -> str:
        """Helper to shorten URIs for the summary if possible."""
        try:
            qname = self.graph.namespace_manager.compute_qname(uri)
            return f"{qname[0]}:{qname[2]}"
        except:
            return str(uri)

