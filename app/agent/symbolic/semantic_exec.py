from typing import Dict, Any, List, Optional
import logging
import uuid
import json
from rdflib import Graph, Literal, URIRef, Namespace, RDF
from rdflib.namespace import XSD, RDFS
from datetime import datetime, timezone

from app.agent.common.memory.belief import BeliefBase
from app.agent.common.executor import ToolExecutor
from app.agent.symbolic.ontology import OperatorSpec, InputBinding, GraphTemplate, OperatorSpec
from app.agent.symbolic.namespaces import FIN, EX, USER
from app.agent.common.memory.state import Action

logger = logging.getLogger(__name__)

def _to_uri(qname: str) -> URIRef:
    """Helper to resolve compact URIs (e.g., 'fin:Company') to full URIRefs."""
    if qname.startswith("fin:"):
        return FIN[qname.split(":")[1]]
    elif qname.startswith("ex:"):
        return EX[qname.split(":")[1]]
    elif qname.startswith("user:"):
        return USER[qname.split(":")[1]]
    elif qname.startswith("rdfs:"):
        return RDFS[qname.split(":")[1]]
    elif qname.startswith("rdf:"):
        return RDF[qname.split(":")[1]]
    elif qname.startswith("xsd:"):
        return XSD[qname.split(":")[1]]
    return URIRef(qname)

class SemanticExecutor:
    """
    Component 2.2: The Semantic Executor.
    Refactored for Pillars 1, 2, 3:
    - Pillar 1: No SPARQL Insert Strings (uses merge_graph).
    - Pillar 2: Pipeline (Normalize -> Lift).
    - Pillar 3: Deterministic Binding Strategies.
    """
    def __init__(self, tool_executor: ToolExecutor, belief_base: BeliefBase):
        self.tool_executor = tool_executor
        self.belief_base = belief_base

    async def execute_operator(self, operator: OperatorSpec) -> str:
        """
        Orchestrates the execution:
        1. Bind (Strategy) -> 2. Execute -> 3. Normalize -> 4. Lift -> 5. Merge
        """
        run_id = str(uuid.uuid4())[:8]
        
        # 1. Binding (Pillar 3)
        logger.info(f"Binding arguments for {operator.tool_name} with strategies...")
        try:
            tool_args = self._bind_arguments(operator.argument_query, operator.inputs)
            logger.info(f"Bound args: {tool_args}")
        except Exception as e:
            logger.error(f"Binding failed: {e}")
            return f"Binding Error: {e}"

        # 2. Execution
        action = Action(tool_name=operator.tool_name, tool_args=tool_args)
        try:
            raw_result_str = await self.tool_executor.aexecute(action)
        except Exception as e:
            logger.error(f"Tool execution failed: {e}")
            return f"Tool Error: {e}"

        # 3. Output Pipeline (Pillar 2) & 4. Graph Merging (Pillar 1)
        try:
            # Phase A: Normalize (Simplistic JSON Parse for now)
            canonical_data = self._normalize_output(raw_result_str)
            
            # Phase B: Lift
            output_graph = self._lift_to_rdf(canonical_data, operator.output_template, run_id)
            
            # Phase C: Merge
            self.belief_base.merge_graph(output_graph, target="world")
            
        except Exception as e:
            logger.error(f"Output processing failed: {e}")
            return f"Output Error: {e}"
        
        return raw_result_str

    def _bind_arguments(self, query: str, inputs: List[InputBinding]) -> Dict[str, Any]:
        """
        Pillar 3: Deterministic Binding Strategies.
        Executes query and applies UNIQUE, FIRST, COLLECT, etc.
        """
        results = self.belief_base.select(query)
        bound_args = {}

        if not results:
             # If results are empty, and any strategy implies requirement, we might error or pass None.
             logger.warning("Argument query returned no results.")

        for binding in inputs:
            arg_name = binding.arg_name
            query_var = binding.query_variable
            strategy = binding.strategy
            
            # Extract values for this variable from the rows
            values = [row.get(query_var) for row in results if row.get(query_var) is not None]
            
            if strategy == "UNIQUE":
                if len(values) == 0:
                    raise ValueError(f"Strategy UNIQUE failed for '{arg_name}': No values found.")
                if len(set(values)) > 1:
                    raise ValueError(f"Strategy UNIQUE failed for '{arg_name}': Multiple values found {set(values)}.")
                bound_args[arg_name] = values[0]
            
            elif strategy == "FIRST":
                if len(values) > 0:
                    bound_args[arg_name] = values[0]
                else:
                    pass # Optional?
            
            elif strategy == "COLLECT" or strategy == "ALL":
                bound_args[arg_name] = values
            
            elif strategy == "COALESCE":
                if len(values) > 0:
                    bound_args[arg_name] = values[0]
            
            else:
                logger.warning(f"Unknown strategy '{strategy}', defaulting to FIRST.")
                if values:
                     bound_args[arg_name] = values[0]

        return bound_args

    def _normalize_output(self, raw_str: str) -> Any:
        """
        Pillar 2 Phase A: Normalizer.
        Raw JSON string -> Canonical Dictionary/List.
        """
        try:
            data = json.loads(raw_str)
        except json.JSONDecodeError:
            data = {"content": raw_str}
        return data

    def _lift_to_rdf(self, canonical_data, template: GraphTemplate, run_id: str) -> Graph:
        g = Graph()

        g.bind("fin", FIN)
        g.bind("ex", EX)
        g.bind("user", USER)

        session_uri = self.belief_base.get_session_uri()
        
        # Determine the root class type
        root_class_uri = _to_uri(template.root_class)
 
        items = canonical_data if isinstance(canonical_data, list) else [canonical_data]
        
        for item in items:
            if not isinstance(item, dict):
                 continue
            
            # Create Unit ID
            uid = item.get("id") or item.get("symbol") or item.get("ticker") or uuid.uuid4().hex[:6]
            entity_uri = EX[f"{template.root_class.split(':')[1]}_{run_id}_{uid}"]
            
            g.add((entity_uri, RDF.type, root_class_uri))
            
            simple_type = template.root_class.split(':')[1]  # QuantitativeStrategy
            
            if "Strategy" in simple_type:
                g.add((session_uri, EX.hasStrategy, entity_uri))
            elif "Thesis" in simple_type:
                g.add((session_uri, EX.hasThesis, entity_uri))
                # Also link status if present
            elif "Company" in simple_type:

                 pass
            elif "Metric" in simple_type:
                symbol = item.get("symbol") or item.get("ticker")
                if symbol:

                    pass

            for rule in template.attributes:
                val = item.get(rule.json_path)
                if val is not None:
                    # Convert datatype
                    lit = Literal(val) # Default
                    if rule.data_type == "decimal":
                        lit = Literal(val, datatype=XSD.decimal)
                    elif rule.data_type == "integer":
                        lit = Literal(val, datatype=XSD.integer)
                    elif rule.data_type == "datetime":
                        lit = Literal(val, datatype=XSD.dateTime)
                    
                    g.add((entity_uri, _to_uri(rule.ontology_predicate), lit))
                    
                    if rule.ontology_predicate == "fin:ticker" and "Metric" in simple_type:

                        c_uri = self._find_company_uri(val)
                        if c_uri:
                             g.add((entity_uri, FIN.aboutEntity, c_uri))


            if template.root_class == "fin:Company":

                context_uri = self._get_deliberative_context()
                if context_uri:
                    ws_res = self.belief_base.select(f"""
                        PREFIX fin: <{FIN}>
                        SELECT ?ws WHERE {{ <{context_uri}> fin:workingSet ?ws }} LIMIT 1
                    """, target="workbench")
                    
                    if ws_res:
                        ws_uri = ws_res[0]["ws"]
                        g.add((URIRef(ws_uri), FIN.includes, entity_uri))
                        logging.info(f"Linked Company {entity_uri} to WorkingSet {ws_uri}")
                    else:
                        logging.warning(f"No WorkingSet found for context {context_uri}, cannot link Company.")

        return g

    def _get_deliberative_context(self) -> Optional[str]:
        session_uri = self.belief_base.get_session_uri()
        res = self.belief_base.select(f"""
            PREFIX ex: <{EX}>
            SELECT ?ctx WHERE {{ <{session_uri}> ex:hasDeliberativeContext ?ctx }} LIMIT 1
        """, target="world")
        if res:
            return res[0]["ctx"]
        return None

    def _find_company_uri(self, ticker: str) -> Optional[URIRef]:
        """
        Robustly finds a Company URI by ticker.
        """
        query = f"""
            PREFIX fin: <{FIN}>
            SELECT ?c WHERE {{ ?c a fin:Company ; fin:ticker "{ticker}" }} LIMIT 1
        """
        rows = self.belief_base.select(query, target="world")
        if rows:
            return URIRef(rows[0]["c"])
        return None
