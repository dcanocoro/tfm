from typing import Dict, Any, List, Union
import logging
import uuid
import json
from rdflib import Graph, Literal, URIRef, Namespace, RDF

from app.agent.memory.belief import BeliefBase
from app.agent.execution.executor import ToolExecutor
from app.agent.planning.symbolic_planner import OperatorSpec
from app.agent.memory.state import Action

logger = logging.getLogger(__name__)

# Namespaces
EX = Namespace("http://fin-agent.org/memory/")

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
            tool_args = self._bind_arguments(operator.argument_query, operator.input_spec)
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
            # Phase A: Normalize
            canonical_data = self._normalize_output(raw_result_str, operator.output_spec)
            
            # Phase B: Lift
            output_graph = self._lift_to_rdf(canonical_data, operator.output_spec, run_id)
            
            # Phase C: Merge
            self.belief_base.merge_graph(output_graph)
            
        except Exception as e:
            logger.error(f"Output processing failed: {e}")
            return f"Output Error: {e}"
        
        return raw_result_str

    def _bind_arguments(self, query: str, input_spec: Dict[str, Any]) -> Dict[str, Any]:
        """
        Pillar 3: Deterministic Binding Strategies.
        Executes query and applies UNIQUE, FIRST, COLLECT, etc.
        """
        results = self.belief_base.select(query)
        bound_args = {}

        if not results:
             # If results are empty, and any strategy implies requirement, we might error or pass None.
             # For now, pass empty, but strategies below act on 'results'.
             logger.warning("Argument query returned no results.")

        for arg_name, spec in input_spec.items():
            query_var = spec.get("var")
            strategy = spec.get("strategy", "FIRST") # Default
            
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
                    # Optional? Or error? Letting it be None or skipping implies optional.
                    # User said "Voraz", implies just taking one if available.
                    pass
            
            elif strategy == "COLLECT" or strategy == "ALL":
                # User wants a list
                bound_args[arg_name] = values
            
            elif strategy == "COALESCE":
                # Not fully specified in spec how COALESCE list is passed in v0 input_spec 
                # (which maps 1 var). 
                # Assuming COALESCE implies "FindFirstNonNull" from the query rows? 
                # Or multiple variables?
                # User example: "intentar usar ISIN, si no, Ticker".
                # This implies input_spec might have list of vars for COALESCE.
                # But our Spec def only had "var": "string".
                # Handling basic FIRST not null behavior on the single var column.
                if len(values) > 0:
                    bound_args[arg_name] = values[0]
            
            else:
                logger.warning(f"Unknown strategy '{strategy}', defaulting to FIRST.")
                if values:
                     bound_args[arg_name] = values[0]

        return bound_args

    def _normalize_output(self, raw_str: str, output_spec: Dict[str, Any]) -> Any:
        """
        Pillar 2 Phase A: Normalizer.
        Raw JSON string -> Canonical Dictionary/List.
        Applies renaming rules.
        """
        try:
            data = json.loads(raw_str)
        except json.JSONDecodeError:
            # If not JSON, return as is (maybe raw text content)
            # Wrap in dict for uniform handling?
            return {"content": raw_str}

        norm_rules = output_spec.get("normalization", {})
        
        def normalize_item(item):
            if not isinstance(item, dict):
                return item
            new_item = {}
            for k, v in item.items():
                # Apply mapping if exists, else keep key
                new_key = norm_rules.get(k, k)
                new_item[new_key] = v
            return new_item

        if isinstance(data, list):
            return [normalize_item(i) for i in data]
        elif isinstance(data, dict):
            return normalize_item(data)
        return data

    def _lift_to_rdf(self, canonical_data: Any, output_spec: Dict[str, Any], run_id: str) -> Graph:
        """
        Pillar 2 Phase B: Lifter.
        Canonical Data -> RDF Graph.
        Agnostic of source tool.
        """
        g = Graph()
        g.bind("ex", EX)
        
        lifting_map = output_spec.get("lifting", {})
        root_concept = output_spec.get("root_concept", "ex:Result")
        item_concept = output_spec.get("item_concept", "ex:Item")
        root_predicate = output_spec.get("root_predicate", "ex:hasItem")
        
        # Helper to CREATE URI
        def make_uri(concept_name, unique_suffix):
             # clean concept name (remove ex:)
             safe_base = concept_name.split(":")[-1] if ":" in concept_name else concept_name
             return EX[f"{safe_base}_{unique_suffix}"]

        # 1. Create Root Node
        # E.g. ex:Universe_{run_id}
        root_uri = make_uri(root_concept, run_id)
        
        # Link CurrentSession -> Root (We assume CurrentSession exists or we define it)
        # In v0 we just add it to the graph. The Orchestrator or Ontology might imply ex:CurrentSession.
        # User template used: ex:CurrentSession ex:hasUniverse ...
        # We need to preserve this "Effect".
        # The output_spec has "relationship" in my updated ontology?
        # Let's check "root_predicate" usage from the SPEC or infer?
        # In SelectUniverse: root_concept="ex:Universe".
        # But how do we link to ex:CurrentSession?
        # It seems implicit for v0 or we need a specific "session_predicate" in spec.
        # I'll add a manual link to CurrentSession for now as it was in the templates.
        
        # Use the concept name to guess predicate? 
        # SelectUniverse template: ex:CurrentSession ex:hasUniverse ...
        # AnalyzeMetrics template: ex:CurrentSession ex:hasMetrics ...
        # I will infer: ex:has{Concept} or just use a generic link if not in spec.
        # But wait, input_spec had "root_predicate" for ITEMS.
        
        # I will assume ex:CurrentSession exists and link Root to it.
        # Link name based on root_concept? ex:hasUniverse?
        # Let's try to deduce from root_concept name: "ex:Universe" -> "ex:hasUniverse"
        root_type_name = root_concept.split(":")[-1]
        session_pred = EX[f"has{root_type_name}"] 
        g.add((EX["CurrentSession"], session_pred, root_uri))
        g.add((root_uri, RDF.type, URIRef(root_concept.replace("ex:", "http://fin-agent.org/memory/"))))

        # 2. Process Items
        items = canonical_data if isinstance(canonical_data, list) else [canonical_data]
        
        for item in items:
            if not isinstance(item, dict):
                continue
                
            # Create Item URI
            # Use 'ticker' or 'id' if available for stability, else random
            # lifting map check?
            uid = uuid.uuid4().hex[:4]
            # Try to find semantic ID
            if "ticker" in item:
                uid = item["ticker"]
            elif "id" in item:
                uid = item["id"]
                
            item_uri = make_uri(item_concept, f"{run_id}_{uid}")
            
            # Link Root -> Item
            g.add((root_uri, URIRef(root_predicate.replace("ex:", "http://fin-agent.org/memory/")), item_uri))
            g.add((item_uri, RDF.type, URIRef(item_concept.replace("ex:", "http://fin-agent.org/memory/"))))
            
            # Add Properties (Lifting)
            for k, v in item.items():
                if k in lifting_map:
                    pred_name = lifting_map[k]
                    # Create literal
                    # Simple literal for now. XSD types could be inferred if needed.
                    g.add((item_uri, URIRef(pred_name.replace("ex:", "http://fin-agent.org/memory/")), Literal(v)))
        
        return g
