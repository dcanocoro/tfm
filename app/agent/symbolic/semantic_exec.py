from typing import Dict, Any
import logging
import uuid
import json
from rdflib import Graph, Literal, URIRef, Namespace, RDF
from rdflib.namespace import XSD
from datetime import datetime, timezone

from app.agent.common.memory.belief import BeliefBase
from app.agent.common.executor import ToolExecutor
from app.agent.symbolic.symbolic_planner import OperatorSpec
from app.agent.common.memory.state import Action

logger = logging.getLogger(__name__)

EX = Namespace("http://fin-agent.org/memory/")

def _to_uri(ex_qname: str) -> URIRef:
    # ex:UniverseRun -> http://fin-agent.org/memory/UniverseRun
    if ex_qname.startswith("ex:"):
        return URIRef(ex_qname.replace("ex:", str(EX)))
    return URIRef(ex_qname)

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
            self.belief_base.merge_graph(output_graph, target="world")
            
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
            # Wrap in dict for uniform handling
            data = {"content": raw_str}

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

    def _lift_to_rdf(self, canonical_data, output_spec, run_id: str) -> Graph:
        g = Graph()
        g.bind("ex", EX)

        session_uri = self.belief_base.get_session_uri()

        lifting_map = output_spec.get("lifting", {})
        item_concept = output_spec.get("item_concept")          # e.g. ex:Company
        root_concept = output_spec.get("root_concept")          # e.g. ex:UniverseRun
        domain_concept = output_spec.get("domain_concept")      # e.g. ex:Universe (optional)
        root_predicate = output_spec.get("root_predicate")      # e.g. ex:includesCompany (domain->item)
        session_link_pred = output_spec.get("session_link_predicate")  # e.g. ex:latestUniverseRun
        run_produces_pred = output_spec.get("run_produces_predicate")  # e.g. ex:producedUniverse

        if not (root_concept and session_link_pred):
            raise ValueError("output_spec must define 'root_concept' and 'session_link_predicate'.")

        root_uri = EX[f"{root_concept.split(':')[-1]}_{run_id}"]
        g.add((root_uri, RDF.type, _to_uri(root_concept)))
        g.add((root_uri, EX.runId, Literal(run_id)))
        g.add((root_uri, EX.generatedAt, Literal(datetime.now(timezone.utc).isoformat(), datatype=XSD.dateTime)))

        # Link session -> latestRun (monotonic pointer)
        g.add((session_uri, _to_uri(session_link_pred), root_uri))

        # Optional: create “domain object” produced by the run (Universe, Thesis, etc.)
        domain_uri = None
        if domain_concept and run_produces_pred:
            domain_uri = EX[f"{domain_concept.split(':')[-1]}_{run_id}"]
            g.add((domain_uri, RDF.type, _to_uri(domain_concept)))
            g.add((root_uri, _to_uri(run_produces_pred), domain_uri))

        # Decide where items hang from:
        # If domain_uri exists -> domain_uri root_predicate item_uri
        # else -> root_uri root_predicate item_uri
        container_uri = domain_uri or root_uri

        items = canonical_data if isinstance(canonical_data, list) else [canonical_data]

        if item_concept and root_predicate:
            for item in items:
                if not isinstance(item, dict):
                    continue
                uid = item.get("ticker") or item.get("id") or uuid.uuid4().hex[:6]
                item_uri = EX[f"{item_concept.split(':')[-1]}_{run_id}_{uid}"]
                g.add((item_uri, RDF.type, _to_uri(item_concept)))
                g.add((container_uri, _to_uri(root_predicate), item_uri))

                for k, v in item.items():
                    if k in lifting_map:
                        pred = _to_uri(lifting_map[k])
                        # Literal simple (v0). Tipado fino se puede añadir luego.
                        g.add((item_uri, pred, Literal(v)))
        else:
            # Single-object result: lift mapped fields into container_uri itself
            if isinstance(canonical_data, dict):
                for k, v in canonical_data.items():
                    if k in lifting_map:
                        pred = _to_uri(lifting_map[k])
                        g.add((container_uri, pred, Literal(v)))

        return g
