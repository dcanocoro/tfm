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
            # If not JSON, return as is (maybe raw text content)
            # Wrap in dict for uniform handling if it's acceptable string content
            data = {"content": raw_str}
        return data

    def _lift_to_rdf(self, canonical_data, template: GraphTemplate, run_id: str) -> Graph:
        g = Graph()
        # Bind common prefixes for cleaner output/debug
        g.bind("fin", FIN)
        g.bind("ex", EX)
        g.bind("user", USER)

        session_uri = self.belief_base.get_session_uri()
        
        # Determine the root class type
        root_class_uri = _to_uri(template.root_class)
        # We assume we are creating a new instance of this root class?
        # Or linking to an existing one?
        # For operators like Thesis or Strategy, we create a new one.
        # But wait, looking at the previous logic, there was a distinction between:
        # - "Run" object (Event)
        # - "Domain" object (Entity)
        # The new GraphTemplate seems to map directly to Domain Objects (e.g. InvestorProfile, Company).
        # We need to maintain the provenance (Run -> Object).
        # However, the GraphTemplate in ontology.py ONLY describes the Domain Object.
        # We must implicitly create the provenance wrapper or assume the template handles it?
        # The user request says: "SemanticExecutor -> Ejecuta herramientas y convierte JSON -> RDF usando GraphTemplate (Pydantic)."
        # And "Using the configuration from GraphTemplate (root_class, attributes)".
        
        # PROVENANCE STRATEGY (Implicit):
        # We will create the Entity specified by template.root_class.
        # We will ALSO link it to the session.
        # How do we know the specific relation? (e.g. hasProfile, hasStrategy).
        # In the old code, it was config driven (session_link_predicate). 
        # In the new code, `OperatorSpec` doesn't have `session_link_predicate`.
        # BUT, `SymbolicEngine.astream_loop` explicitly links `latestProfileRun`.
        # Maybe we rely on the attributes to define the structure?
        # OR, maybe we just create the entities and let the engine/inference handle the rest?
        # The prompt says: "SymbolicEngine -> Orquesta y escribe RDF usando Namespaces correctos... SemanticExecutor -> ... convierte JSON -> RDF"
        
        # Let's inspect the `output_template` in `ontology.py`:
        # - InvestorProfile
        # - QuantitativeStrategy
        # - Company
        # - MarketMetric
        # - InvestmentThesis
        
        # Issue: How do we link these to the Session or Context?
        # - InvestorProfile: linked manually in Grounding (SymbolicEngine).
        # - Strategy: linked by `hasStrategy`?
        # - Company: linked by `workingSet`?
        # - Metric: linked by `aboutEntity`?
        # - Thesis: linked by `hasThesis`?
        
        # The `GraphTemplate` DOES NOT have the parent link predicate.
        # Wait, I missed something?
        # `GraphTemplate` has `parent_relation_predicate: Optional[str] = None # Cómo se une el anidado al padre`
        # But for the root... ?
        
        # Re-reading user request: "SymbolicEngine registers that a profile run occurred... but doesn't link... Consequence: OP 2 never activates".
        # This implies SemanticExecutor MIGHT NOT BE RESPONSIBLE for the session link anymore?
        # OR we need to infer it.
        
        # Let's support creating the object(s) defined by the template.
        # Linking them to the session might be done via a generic "ex:hasEntity" or specific logic?
        # The old code had `session_link_pred` in `output_spec`.
        # The NEW `OperatorSpec` does NOT have this.
        
        # HYPOTHESIS: The Session Link is either missing in the new design (and needs to be added to GraphTemplate?)
        # OR we just treat them as "Floating" entities that will be queryable by their types?
        # BUT `GOALS` check `?s ex:hasThesis ?t`. So we MUST link to session.
        
        # Let's assume for now we just create the entities. 
        # But wait, how does `FormulateStrategy` link to the session?
        # The precondition checks `?s ex:hasStrategy ?st`.
        # If I don't link it, the next step fails.
        
        # Let's heuristically link based on type? Or just attach to session with a generic predicate `ex:produced`?
        # Or maybe I should modify `GraphTemplate` to include `session_predicate`?
        # I cannot change `ontology.py` structure too much unless required.
        # The `GraphTemplate` definition in `ontology.py` shows:
        # `root_class: str`
        # `attributes: List[LiftingRule]`
        # `nested_objects: Dict`
        # `parent_relation_predicate: Optional[str]`
        
        # The user instructions for Step 3 say:
        # "SymbolicEngine... Al crear el perfil inicial, añadir explícitamente la tripleta..."
        # This suggests the engine handles some linking?
        # But the engine only handles likely the *Initial* grounding profile.
        # What about `FormulateStrategy` -> `QuantitativeStrategy`?
        
        # Let's just create the objects.
        # AND we will link the ROOT object to the session using `ex:has{ClassName}` convention?
        # E.g. `ex:hasQuantitativeStrategy`.
        # This seems robust enough for now given strict constraints.
        
        # Also, for `Company` (BuildUniverse), we produce a LIST of matches.
        # They should be part of the `WorkingSet`.
        # `BuildUniverse` precondition: `FILTER NOT EXISTS { ?ctx fin:workingSet ?ws . ?ws fin:includes ?c . }`
        # Use `ex:hasEntity` ?
        
        # Let's look at `BuildUniverse` output template:
        # root_class="fin:Company"
        # It creates companies.
        # But they need to be in the working set.
        
        # I will implement a heuristic:
        # 1. Create the instances.
        # 2. If it's a list, we might need a container.
        # 3. Use `ex:latestResult` to point to them?
        
        # Better approach: The `SemanticExecutor` in this refactor focuses on "Lifting Data to RDF".
        # The `SymbolicEngine` or `Planner` might act on the result?
        # The `execute_operator` returns `raw_result_str`.
        # The `SemanticExecutor` MERGES the graph.
        
        # I will generate:
        # - The entity instances.
        # - A generic link to the session `ex:generated {Entity}`?
        # - Or `ex:has{SimpleName}`.
        
        # Let's stick to the convention seen in `ontology.py` preconditions:
        # `ex:hasStrategy`, `fin:workingSet`, `ex:hasThesis`.
        
        # I will map `root_class` to `has{SimpleName}` or `fin:{SimpleName}`?
        # `fin:QuantitativeStrategy` -> `ex:hasStrategy`?
        # `fin:Company` -> `fin:includes` (into WorkingSet?)
        
        # CRITICAL: The `OperatorSpec` lacks info on WHERE to put the result in the graph topology (Session vs Context vs WorkingSet).
        # I'll implement a fallback:
        # 1. Create the entities.
        # 2. Add `(session, ex:hasResult, entity_uri)`
        # 3. Add `(session, ex:has{Type}, entity_uri)` (heuristic)
        
        items = canonical_data if isinstance(canonical_data, list) else [canonical_data]
        
        for item in items:
            if not isinstance(item, dict):
                 continue
            
            # Create Unit ID
            uid = item.get("id") or item.get("symbol") or item.get("ticker") or uuid.uuid4().hex[:6]
            entity_uri = EX[f"{template.root_class.split(':')[1]}_{run_id}_{uid}"]
            
            g.add((entity_uri, RDF.type, root_class_uri))
            
            # Heuristic Link to Session (Essential for progress)
            # We derive the predicate from the Class Name: e.g. QuantitativeStrategy -> hasQuantitativeStrategy (or hasStrategy)
            # Preconditions use: ex:hasStrategy, ex:hasThesis.
            # So I will try to support `hasStrategy` and `hasThesis`.
            simple_type = template.root_class.split(':')[1]  # QuantitativeStrategy
            
            if "Strategy" in simple_type:
                g.add((session_uri, EX.hasStrategy, entity_uri))
            elif "Thesis" in simple_type:
                g.add((session_uri, EX.hasThesis, entity_uri))
                # Also link status if present
            elif "Company" in simple_type:
                 # Companies go to WorkingSet?
                 # We need the `fin:DeliberativeContext`.
                 # Let's find the context and working set.
                 # This is getting complex for `_lift_to_rdf`.
                 # Ideally, we link to session/context.
                 # Let's assume `ex:hasResult` and the engine/ontology rules handle the rest?
                 pass
            elif "Metric" in simple_type:
                # Metrics must link to the Company: `fin:aboutEntity`
                # The item has `symbol`. We need to find the company URI for that symbol.
                symbol = item.get("symbol") or item.get("ticker")
                if symbol:
                    # We can't query the belief base here easily if we are just building a graph? 
                    # We can, we have self.belief_base in the class.
                    # But for performance/purity, we might just construct the URI if it's deterministic.
                    # Company URI format: EX.Company_{run_id}_{symbol} ... wait, we don't know the run_id of the company creation.
                    # So we should probably use a query or a consistent ID scheme.
                    # Let's use the symbol to try to link?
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
                    
                    # Special Handling for Metrics linking to Company
                    # If this predicate is 'fin:ticker', we might want to also add 'fin:aboutEntity' if we can resolve it.
                    if rule.ontology_predicate == "fin:ticker" and "Metric" in simple_type:
                        # Try to find company with this ticker
                        # Query: SELECT ?c WHERE { ?c a fin:Company ; fin:ticker "SYMBOL" }
                        # We defer this to the engine or do it here?
                        # Let's do a best effort lookup?
                        # Or just add the ticker literal and let a Rule/Inference handle it?
                        # The precondition for GenerateThesis is: `?obs fin:aboutEntity ?c`.
                        # So we MUST link it.
                        c_uri = self._find_company_uri(val)
                        if c_uri:
                             g.add((entity_uri, FIN.aboutEntity, c_uri))

            # [FIX] If the entity is a Company, link it to the WorkingSet (OP3 -> OP4 Chaining)
            if template.root_class == "fin:Company":
                # Need to find the WorkingSet of the current session
                context_uri = self._get_deliberative_context()
                if context_uri:
                    # Query for the WorkingSet linked to this context
                    # Use FIN.workingSet as per WorkbenchAPI/Ontology
                    ws_res = self.belief_base.select(f"""
                        PREFIX fin: <{FIN}>
                        SELECT ?ws WHERE {{ <{context_uri}> fin:workingSet ?ws }} LIMIT 1
                    """, target="workbench")
                    
                    if ws_res:
                        ws_uri = ws_res[0]["ws"]
                        # Link Company to WorkingSet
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
        # [FIX] Use select instead of select_one (which doesn't exist)
        # Also query using FIN.ticker as primary, but fallback to others if needed?
        # Ontology says fin:ticker.
        query = f"""
            PREFIX fin: <{FIN}>
            SELECT ?c WHERE {{ ?c a fin:Company ; fin:ticker "{ticker}" }} LIMIT 1
        """
        rows = self.belief_base.select(query, target="world")
        if rows:
            return URIRef(rows[0]["c"])
        return None
