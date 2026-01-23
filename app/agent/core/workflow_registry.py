from __future__ import annotations
from typing import List, Dict, Any, Optional
from pydantic import BaseModel
from app.agent.core.state import Action

class ActionTemplate(BaseModel):
    """
    Represents a template for an action to be executed.
    Placeholders in tool_args (e.g., "{ticker}") will be replaced by workflow parameters.
    """
    tool_name: str
    tool_args: Dict[str, Any]

    def resolve(self, params: Dict[str, Any]) -> Action:
        """
        Resolves the template into an executable Action by substituting parameters.
        """
        resolved_args = {}
        for k, v in self.tool_args.items():
            if isinstance(v, str) and v.startswith("{") and v.endswith("}"):
                param_key = v[1:-1]
                if param_key in params:
                    resolved_args[k] = params[param_key]
                else:
                    # Keep original if param not found, or maybe raise error? 
                    # For now keep original to be safe or maybe user meant literal.
                    # But ideally we expect params to be there.
                    resolved_args[k] = v 
            else:
                resolved_args[k] = v
        
        return Action(tool_name=self.tool_name, tool_args=resolved_args)

class Workflow(BaseModel):
    id: str
    description: str
    steps: List[ActionTemplate]

class WorkflowRegistry:
    def __init__(self):
        self._workflows: Dict[str, Workflow] = {}
        self._load_defaults()

    def _load_defaults(self):
        """
        Populate with some default hardcoded workflows for testing/demo.
        """
        # Sample Workflow 1: Financial Summary
        # 1. Get Financial Data
        # 2. Compute Price Metrics
        self.register(Workflow(
            id="financial_summary",
            description="Retrieves financial data and computes metrics for a given ticker.",
            steps=[
                ActionTemplate(
                    tool_name="get_financial_data",
                    tool_args={"ticker": "{ticker}"}
                ),
                ActionTemplate(
                    tool_name="compute_price_metrics",
                    tool_args={"financial_data": "PREV_STEP_OUTPUT"} # Note: Handling data passing might be tricky. 
                    # Requirement says "Scratchpad can be used... Future: persist progress".
                    # Requirement 8: "Scratchpad can be used to... Share data between steps." 
                    # For V1, let's assume tools might look up data in context/scratchpad OR 
                    # we do simple prev result injection if needed.
                    # BUT wait, the prompt says "Each action ... Can produce an output intermediate. ... Scratchpad can be used".
                    # Let's keep it simple: The tools themselves might need to be smart or we pass inputs.
                    # Re-reading: "Workflow... sequence where each action... can produce output... can affect state".
                    # "No conditional logic".
                    # Let's stick to simple param substitution for now. 
                    # If a tool needs output from previous, maybe it reads from shared state/mem?
                    # The user prompt: "Action Mode... determinist sequences...".
                    # Let's assume for this "Financial Summary" examle, `compute_price_metrics` might take raw data.
                    # If `get_financial_data` returns a string/json and puts it in history/ledger.
                    # `compute_price_metrics` might need that data.
                    # For this pass, I will just pass the Ticker again if that helps, or assume the agent state has the data.
                    # Actually `compute_price_metrics` usually takes a strict input.
                    # Let's check `executor.py` registry.
                    # `get_financial_data` -> `tool_finance.get_financial_data`
                    # `compute_price_metrics` -> `tool_analytics.compute_price_metrics`
                    # Let's check their sigs if possible.
                    # But for now, I will just implement the structure.
                )
            ]
        ))
        
        # A simpler one that just queries news
        self.register(Workflow(
            id="market_news",
            description="Search for latest market news.",
            steps=[
                ActionTemplate(
                    tool_name="search_market_news",
                    tool_args={"query": "{query}"}
                )
            ]
        ))

    def register(self, workflow: Workflow):
        self._workflows[workflow.id] = workflow

    def get_workflow(self, workflow_id: str) -> Optional[Workflow]:
        return self._workflows.get(workflow_id)
