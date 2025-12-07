from rdflib import Graph, Literal, RDF, URIRef
from rdflib.plugins.sparql import prepareQuery
import logging

logger = logging.getLogger(__name__)

class BeliefBase:
    """
    Component A: The Belief Base (Long-Term Memory)
    Wraps rdflib.Graph to provide persistent semantic knowledge.
    """
    def __init__(self, rdf_source: str = "memory.ttl"):
        self.graph = Graph()
        self.source_file = rdf_source
        try:
            self.graph.parse(self.source_file, format="turtle")
            logger.info(f"Loaded BeliefBase from {self.source_file}")
        except FileNotFoundError:
            logger.warning(f"BeliefBase source {self.source_file} not found. Starting flexible.")
        except Exception as e:
             logger.error(f"Failed to load BeliefBase: {e}")

    def save(self):
        """Persists the current graph to file."""
        self.graph.serialize(destination=self.source_file, format="turtle")

    def get_context_snapshot(self, query_topic: str) -> str:
        """
        Retrieves relevant triples based on a keyword/topic.
        This is a rudimentary search. In production, use vector embeddings or more complex SPARQL.
        """
        # Simple implementation: Find triples where the topic appears in subject or object
        # We'll just dump the whole graph if it's small, or do a keyword match
        
        # For this POC, let's just return all triples as a string if the graph is small,
        # or implement a simple filter.
        
        relevant_triples = []
        for s, p, o in self.graph:
            if query_topic.lower() in str(s).lower() or query_topic.lower() in str(o).lower():
                relevant_triples.append(f"{s} {p} {o}")
        
        if not relevant_triples:
             return "No relevant beliefs found."
             
        return "\n".join(relevant_triples)

    def apply_belief_revision(self, sparql_update: str) -> bool:
        """Applies a SPARQL update query to modify the graph."""
        try:
            self.graph.update(sparql_update)
            self.save()
            return True
        except Exception as e:
            logger.error(f"Belief revision failed: {e}")
            return False

    def add_triple(self, subject: str, predicate: str, object_: str):
        """Helper to safely add a triple."""
        s = URIRef(subject) if subject.startswith("http") else Literal(subject)
        p = URIRef(predicate) if predicate.startswith("http") else Literal(predicate)
        o = URIRef(object_) if object_.startswith("http") else Literal(object_)
        
        self.graph.add((s, p, o))
        self.save()
