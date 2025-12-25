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
        
        # Explicit binding to ensure qnames work for summary
        self.graph.bind("ex", URIRef("http://fin-agent.org/memory/"))
        self.graph.bind("user", URIRef("http://fin-agent.org/user/"))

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

    def get_schema_summary(self) -> str:
        """
        Introspects the graph to find Classes and Properties to build a text summary.
        This summary is used to contextually prompt the LLM for SPARQL generation.
        """
        summary_lines = ["Ontology Schema Summary:"]
        
        # Get Classes
        classes = set()
        for s, p, o in self.graph.triples((None, RDF.type, None)):
            if o in (URIRef("http://www.w3.org/2002/07/owl#Class"), URIRef("http://www.w3.org/2000/01/rdf-schema#Class")):
                classes.add(self._format_uri(s))
        
        if classes:
            summary_lines.append(f"Classes: {', '.join(sorted(classes))}")

        # Get Properties with signatures
        properties = []
        for s, p, o in self.graph.triples((None, RDF.type, None)):
            if o in (URIRef("http://www.w3.org/2002/07/owl#ObjectProperty"), URIRef("http://www.w3.org/2002/07/owl#DatatypeProperty"), URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#Property")):
                # Try to find Domain and Range
                domain = list(self.graph.objects(s, URIRef("http://www.w3.org/2000/01/rdf-schema#domain")))
                range_ = list(self.graph.objects(s, URIRef("http://www.w3.org/2000/01/rdf-schema#range")))
                
                prop_name = self._format_uri(s)
                sig = prop_name
                if domain:
                    sig += f" (domain: {self._format_uri(domain[0])})"
                if range_:
                    sig += f" (range: {self._format_uri(range_[0])})"
                
                properties.append(sig)
        
        if properties:
            summary_lines.append(f"Properties: {', '.join(sorted(properties))}")

        # Explicitly list some key predicates to help the LLM until qname resolution is perfect
        summary_lines.append("\nKey Predicates (use exactly as shown):")
        summary_lines.append("- ex:ownsPortfolio")
        summary_lines.append("- ex:hasPreference")
        summary_lines.append("- ex:preferredRiskLevel")
        summary_lines.append("- ex:preferredSector")
        summary_lines.append("- ex:name")

        return "\n".join(summary_lines)

    def execute_sparql(self, query: str) -> str:
        """
        Executes a raw SPARQL query and returns formatted string results.
        Useful for providing data to the LLM or Agent capabilities.
        """
        try:
            results = self.graph.query(query)
            print(f"Sparql Response: {results}")
            # Retrieve the query type to handle formatting correctly
            query_type = results.type if hasattr(results, 'type') else 'UNKNOWN'

            # 1. ASK Queries
            if query_type == 'ASK':
                return str(results.askAnswer)

            # 2. SELECT Queries
            elif query_type == 'SELECT' or hasattr(results, 'vars'):
                output_lines = []
                headers = results.vars
                if headers:
                    output_lines.append(f"Columns: {', '.join(headers)}")
                
                start_count = len(output_lines)
                for row in results:
                    # row is a result tuple, items correspond to headers
                    row_strs = [str(item) if item is not None else "NONE" for item in row]
                    output_lines.append(" | ".join(row_strs))
                
                # If we only have headers, it means 0 rows
                if len(output_lines) == start_count:
                    return f"No results found. Columns: {', '.join(headers)}"
                
                return "\n".join(output_lines)

            # 3. CONSTRUCT / DESCRIBE Queries (Graph results)
            elif query_type in ('CONSTRUCT', 'DESCRIBE'):
                # results is a Graph object in this case if using rdflib < 6, or a SPARQLResult acting as graph
                # serialize returns bytes normally, decode to str
                g_serialized = results.serialize(format='turtle')
                if isinstance(g_serialized, bytes):
                     return g_serialized.decode('utf-8')
                return str(g_serialized)

            else:
                 return str(results)
            
        except Exception as e:
            logger.error(f"SPARQL execution error: {e}")
            return f"Error executing SPARQL: {e}"

    def _format_uri(self, uri) -> str:
        """Helper to shorten URIs for the summary if possible."""
        # This is a basic implementation. Ideally uses graph.namespace_manager.compute_qname
        try:
            qname = self.graph.namespace_manager.compute_qname(uri)
            return f"{qname[0]}:{qname[2]}"
        except:
            return str(uri)

    def add_triple(self, subject: str, predicate: str, object_: str):
        """Helper to safely add a triple."""
        s = URIRef(subject) if subject.startswith("http") else Literal(subject)
        p = URIRef(predicate) if predicate.startswith("http") else Literal(predicate)
        o = URIRef(object_) if object_.startswith("http") else Literal(object_)
        
        self.graph.add((s, p, o))
        self.save()
