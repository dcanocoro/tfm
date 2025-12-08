from __future__ import annotations
import json
import inspect
from typing import Dict, Any, Protocol, Callable
from app.utils.logging.logger import get_logger

from app.agent.core.state import Action
# We import our new tools package
import app.agent.tools.answer as tool_answer
import app.agent.tools.financial as tool_finance
import app.agent.tools.nl_query as tool_nl_query

# Manual registry of "New Python Tools"
# Key = tool name available to LLM
# Value = Python callable
TOOL_REGISTRY: Dict[str, Callable] = {
    "generate_answer": tool_answer.generate_answer,
    "get_financial_data": tool_finance.get_financial_data,
    "ask_database": tool_nl_query.ask_database,
}

class Executor(Protocol):
    def execute(self, action: Action) -> str:
        ...

class ToolExecutor:
    """
    Executes actions by calling Python functions directly.
    """
    def __init__(self):
        self.logger = get_logger(__name__)

    def execute(self, action: Action) -> str:
        self.logger.info("executing_tool", tool_name=action.tool_name, tool_args=action.tool_args)
        tool_name = action.tool_name
        
        if tool_name not in TOOL_REGISTRY:
            msg = f"Error: Tool '{tool_name}' not found. Available: {list(TOOL_REGISTRY.keys())}"
            self.logger.error("tool_not_found", tool_name=tool_name)
            return msg

        func = TOOL_REGISTRY[tool_name]
        
        # 1. Inspect function signature to validate args (basic check)
        sig = inspect.signature(func)
        bound_args = None
        try:
            bound_args = sig.bind(**action.tool_args)
            bound_args.apply_defaults()
        except TypeError as e:
            self.logger.error("tool_argument_error", error=str(e))
            return f"Error calling {tool_name}: {str(e)}"

        # 2. Execute
        try:
            result = func(*bound_args.args, **bound_args.kwargs)
            
            # 3. Stringify result
            if isinstance(result, str):
                self.logger.info("tool_execution_success", tool_name=tool_name, result_preview=result[:100])
                return result
            
            json_result = json.dumps(result, default=str, ensure_ascii=False)
            self.logger.info("tool_execution_success", tool_name=tool_name, result_preview=json_result[:100])
            return json_result
            
        except Exception as e:
            self.logger.error("tool_execution_failed", tool_name=tool_name, error=str(e))
            return f"Error executing {tool_name}: {str(e)}"
