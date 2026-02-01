from typing import Dict, Any, List
import logging
import uuid
import json

from app.agent.core.belief import BeliefBase
from app.agent.core.executor import ToolExecutor
from app.agent.core.symbolic_planner import OperatorSpec
from app.agent.core.state import Action

logger = logging.getLogger(__name__)

class SemanticExecutor:
    """
    Component 2.2: The Semantic Executor.
    Bridges the gap between Ontology (RDF) and Tools (Python/API).
    Enforces safe binding and output normalization.
    """
    def __init__(self, tool_executor: ToolExecutor, belief_base: BeliefBase):
        self.tool_executor = tool_executor
        self.belief_base = belief_base

    async def execute_operator(self, operator: OperatorSpec) -> str:
        """
        Orchestrates the execution of a symbolic operator:
        Query Args -> Call Tool -> Normalize Result -> Update Belief
        """
        run_id = str(uuid.uuid4())[:8] # Unique ID for this execution instance
        
        # 1. Binding: Get Arguments from Graph
        logger.info(f"Binding arguments for {operator.tool_name}...")
        tool_args = self._bind_arguments(operator.argument_query, operator.tool_args_map)
        logger.info(f"Bound args: {tool_args}")

        # 2. Execution: Call the Tool
        action = Action(tool_name=operator.tool_name, tool_args=tool_args)
        # We reuse the existing ToolExecutor which handles the actual function call
        try:
            result_str = await self.tool_executor.aexecute(action)
        except Exception as e:
            logger.error(f"Tool execution failed: {e}")
            return f"Error: {e}"

        # 3. Normalization: JSON -> RDF Triples
        # We expect the tool to return a JSON string.
        triples_block = self._json_to_rdf_triples(result_str, run_id)
        
        # 4. Effect: Update BeliefBase
        # Inject the triples and the run_id into the effect template
        update_data = {
            "triples": triples_block,
            "run_id": run_id
        }
        
        self.belief_base.update(operator.effect_template, update_data)
        
        return result_str

    def _bind_arguments(self, query: str, args_map: Dict[str, Any]) -> Dict[str, Any]:
        """
        Executes the argument query and maps the result to tool arguments.
        """
        results = self.belief_base.select(query)
        if not results:
            logger.warning("Argument query returned no results. Tools might fail.")
            return {}

        # Default strategy: Take the first row. 
        # If 'list' type is needed, we aggregate.
        first_row = results[0]
        bound_args = {}

        for tool_arg, query_var in args_map.items():
            # If mapped value is a list (e.g. ["company_ticker"]), we want all values for that var
            if isinstance(query_var, list):
                var_name = query_var[0] # e.g. "company_ticker"
                # Collect all values for this var from all rows
                values = [row.get(var_name) for row in results if row.get(var_name)]
                bound_args[tool_arg] = values
            else:
                # specific single value, take from first row
                bound_args[tool_arg] = first_row.get(query_var)

        return bound_args

    def _json_to_rdf_triples(self, json_str: str, run_id: str) -> str:
        """
        Converts a JSON output (list or dict) into a block of RDF triples.
        Constructs deterministic URIs using the run_id.
        """
        try:
            data = json.loads(json_str)
        except json.JSONDecodeError:
            # Fallback for text output? 
            # If it's just text, we might just attach it as a value.
            safe_text = json_str.replace('"', '\\"')
            return f'ex:Execution_{run_id} ex:hasRawOutput "{safe_text}" .'

        triples = []
        
        # Helper to process an item (dict)
        def process_item(item, parent_id=None):
            if not isinstance(item, dict):
                return
            
            # Identify or Generate ID
            # If item has 'ticker' or 'id', use it for semantic ID
            item_id = f"ex:Item_{run_id}_{uuid.uuid4().hex[:4]}"
            if "ticker" in item:
                item_id = f"ex:Company_{item['ticker']}"
            elif "id" in item:
                item_id = f"ex:Entity_{item['id']}"

            # Link to parent if exists (e.g. Universe includes Company)
            if parent_id:
                # We need to know the predicate... 
                # For v0 generic binding, we might just use ex:hasItem
                # But our O2 template says: ex:Universe_{run_id} ex:includesCompany ...
                # So we assume the PARENT is the container.
                pass 
            
            # Properties
            for k, v in item.items():
                if isinstance(v, (str, int, float, bool)):
                    # sanitized literal
                    val_str = str(v).replace('"', '\\"') 
                    triples.append(f'{item_id} ex:{k} "{val_str}" .')
                # Recurse? (Skip for v0 simplicity)
            
            # Special logic for O2 (Universe includes Company)
            # The template handles the connection to the Universe logic?
            # No, the template has {triples}.
            # Operator O2 Template:
            # INSERT DATA {{
            #    ex:CurrentSession ex:hasUniverse ex:Universe_{run_id} .
            #    {triples}
            # }}
            # So {triples} must link ex:Universe_{run_id} to the items if appropriate.
            # But here we don't know we are in O2 explicitly.
            # We just return the item triples + maybe a linkage if we knew the parent.
            
            # Generic approach: Just return the entity descriptions.
            # AND if it looks like a "Company", maybe link it?
            # We rely on the Operator Definition to handle the ROOT linkage?
            # Operator O2 Template: 
            # ex:CurrentSession ex:hasUniverse ex:Universe_{run_id} .
            # {triples} 
            # We need {triples} to contain: ex:Universe_{run_id} ex:includesCompany ex:Company_AAPL .
            
            # Implication: This function needs to know the "context subject" or just return loose facts?
            # User requirement: "SemanticExecutor usa un helper dict_to_triples... ex:Universe_run1 ex:includesCompany ex:Company_AAPL ..."
            # So it seems this helper DOES know about the parent context or generates it?
            
            # Let's assume for v0:
            # If input is a LIST: We treat it as items of the main result.
            # We link them to a generic root or the one defined in template.
            # Actually, the user example shows:
            # ex:Universe_run1 ex:includesCompany ex:Company_AAPL .
            # ex:Company_AAPL ex:ticker "AAPL" .
            
            # So we need to generate that "ex:includesCompany" triple.
            # We can use a property convention or pass a "container_predicate" arg.
            pass

        # Simplified Logic for v0:
        # 1. If list --> Iterate.
        # 2. Main subject ID is implied to be usable in the template.
        # BUT the template uses {run_id}.
        # So: ex:Universe_{run_id} is the subject.
        
        # We will assume a default predicate "ex:includes" or "ex:hasItem".
        # Better: check if it's O2 (Screening) -> ex:includesCompany?
        # This function shouldn't carry specific business logic if possible.
        # But for the requested "safe binding", I'll put some heuristics here or keep it generic (ex:hasItem).
        # Section 5 example: "ex:Universe_run1 ex:includesCompany ex:Company_AAPL"
        
        # I will assume "includes" as a generic predicate for lists.
        # The Ontology can define "ex:includes owl:equivalentProperty ex:includesCompany" if needed, 
        # or we just use ex:hasItem.
        
        root_id = f"ex:Result_{run_id}"
        # However, for O2, the template defines the root as ex:Universe_{run_id}.
        
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    # Guess ID
                    item_id = f"ex:Item_{run_id}_{uuid.uuid4().hex[:4]}"
                    if "ticker" in item:
                        item_id = f"ex:Company_{item['ticker']}"
                    
                    # Link to Root (We assume the Template knows the Root URI, 
                    # but we need to generate the LINK. 
                    # "ex:Universe_{run_id} ex:includesCompany {item_id}"
                    # We can't generate the link to Universe_{run_id} inside {triples} easily 
                    # unless we pass it int.
                    
                    # Alternative: We return triples about the ITEMS only.
                    # And the TEMPLATE iterates? SPARQL INSERT doesn't iterate JSON.
                    
                    # Conclusion: This helper must return the FULL set of triples including connections.
                    # Implementation: We'll construct triples relative to a placeholder ROOT, 
                    # OR we accept that the code below generates linkage to a Root 
                    # that matches the Template conventions.
                    
                    # Let's match the O2 Example exactly.
                    # We need "ex:Universe_{run_id}" to be the subject.
                    # So we use that convention.
                    
                    # Heuristic:
                    # If data looks like companies (has ticker), use ex:Universe_{run_id} -> ex:includesCompany -> ex:Company_{ticker}
                    # If data looks like Metrics, use ex:Metrics_{run_id} -> ...
                    
                    subj_uri = f"ex:Result_{run_id}" # Fallback
                    pred_uri = "ex:hasItem"
                    
                    if "ticker" in item:
                        subj_uri = f"ex:Universe_{run_id}"
                        pred_uri = "ex:includesCompany"
                        item_id = f"ex:Company_{item['ticker']}"
                        
                        # Add item properties
                        for k,v in item.items():
                             val_str = str(v).replace('"', '\\"')
                             triples.append(f'{item_id} ex:{k} "{val_str}" .')

                        # Add Link
                        triples.append(f'{subj_uri} {pred_uri} {item_id} .')

                    elif "pe_ratio" in item or "revenue" in item: # Metrics
                         subj_uri = f"ex:Metrics_{run_id}"
                         # If metrics are for a company?
                         # usually metrics are: {ticker: AAPL, pe: 20}
                         if "ticker" in item:
                             comp_id = f"ex:Company_{item['ticker']}"
                             # Metrics_{run} ex:hasMethodFor ex:Company_AAPL ?
                             # Or ex:Company_AAPL ex:hasMetric ...
                             # Let's just attach metrics to the Company entity directly?
                             for k,v in item.items():
                                 if k != "ticker":
                                     val_str = str(v).replace('"', '\\"')
                                     triples.append(f'{comp_id} ex:{k} "{val_str}" .')
                         else:
                             # independent metrics object
                             triples.append(f'{subj_uri} ex:hasMetricData "..." .')
                    
                    else:
                        # Generic
                        for k,v in item.items():
                             val_str = str(v).replace('"', '\\"')
                             triples.append(f'{item_id} ex:{k} "{val_str}" .')
                        triples.append(f'ex:Result_{run_id} ex:hasItem {item_id} .')
        
        elif isinstance(data, dict):
            # Single object
            # E.g. Thesis
            subj_uri = f"ex:Result_{run_id}"
            if "thesis" in data or "content" in data:
                 subj_uri = f"ex:Thesis_{run_id}"
            
            for k, v in data.items():
                val_str = str(v).replace('"', '\\"')
                triples.append(f'{subj_uri} ex:{k} "{val_str}" .')

        return "\n".join(triples)
