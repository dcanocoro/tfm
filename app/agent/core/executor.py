from __future__ import annotations
import json
import inspect
from typing import Dict, Any, Protocol, Callable

from app.agent.core.state import Action
# We import our new tools package
import app.agent.tools.answer as tool_answer
import app.agent.tools.financial as tool_finance

# Manual registry of "New Python Tools"
# Key = tool name available to LLM
# Value = Python callable
TOOL_REGISTRY: Dict[str, Callable] = {
    "generate_answer": tool_answer.generate_answer,
    "get_financial_data": tool_finance.get_financial_data,
}

class Executor(Protocol):
    def execute(self, action: Action) -> str:
        ...

class ToolExecutor:
    """
    Executes actions by calling Python functions directly.
    """
    def execute(self, action: Action) -> str:
        tool_name = action.tool_name
        
        if tool_name not in TOOL_REGISTRY:
            return f"Error: Tool '{tool_name}' not found. Available: {list(TOOL_REGISTRY.keys())}"

        func = TOOL_REGISTRY[tool_name]
        
        # 1. Inspect function signature to validate args (basic check)
        sig = inspect.signature(func)
        bound_args = None
        try:
            bound_args = sig.bind(**action.tool_args)
            bound_args.apply_defaults()
        except TypeError as e:
            return f"Error calling {tool_name}: {str(e)}"

        # 2. Execute
        try:
            result = func(*bound_args.args, **bound_args.kwargs)
            
            # 3. Stringify result
            if isinstance(result, str):
                return result
            return json.dumps(result, default=str, ensure_ascii=False)
            
        except Exception as e:
            return f"Error executing {tool_name}: {str(e)}"
