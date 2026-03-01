from __future__ import annotations
import json
import inspect
import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Any, Protocol, Callable, Optional

from app.utils.logging.logger import get_logger
from app.agent.common.memory.state import Action
from app.tools.neural.context import ToolContext

import app.tools.neural.answer as tool_answer
import app.tools.neural.financial as tool_finance
import app.tools.neural.nl_query as tool_nl_query
import app.tools.neural.profile as tool_profile
import app.tools.neural.compute_metrics as compute_metrics
import app.tools.neural.web_research as tool_web
import app.tools.neural.education as tool_education
import app.tools.neural.kg_ops as tool_kg

import app.tools.symbolic.strategy as tool_strategy
import app.tools.symbolic.analysis as tool_analysis
import app.tools.symbolic.thesis as tool_thesis
import app.tools.symbolic.screening as tool_screening
import app.tools.symbolic.web_search as tool_web_search
import app.tools.symbolic.goal_ops as tool_goal_ops
import app.tools.symbolic.response_ops as tool_response_ops

TOOL_REGISTRY: Dict[str, Callable] = {
    "generate_answer": tool_answer.generate_answer,
    "get_financial_data": tool_finance.get_financial_data,
    "ask_database": tool_nl_query.ask_database,
    "parse_investor_profile": tool_profile.parse_investor_profile,
    "persist_investor_profile": tool_kg.persist_investor_profile,
    "generate_investment_thesis": tool_thesis.generate_investment_thesis,
    "screen_companies": tool_screening.screen_companies,
    "compute_price_metrics": compute_metrics.compute_price_metrics,
    "search_market_news": tool_web.search_market_news,
    "explain_financial_concept": tool_education.explain_financial_concept,
    "create_quant_strategy": tool_strategy.create_quant_strategy,
    "analyze_universe_metrics": tool_analysis.analyze_universe_metrics,
    "materialize_and_generate_thesis": tool_thesis.materialize_and_generate_thesis,
    "web_search_company": tool_web_search.web_search_company,
    "resolve_focus_entity": tool_goal_ops.resolve_focus_entity,
    "ask_clarifying_question": tool_goal_ops.ask_clarifying_question,
    "answer_directly": tool_response_ops.answer_directly,
    "web_search_general": tool_response_ops.web_search_general,
    "web_search_focused": tool_response_ops.web_search_focused,
    "synthesize_answer": tool_response_ops.synthesize_answer,
    "structure_response": tool_response_ops.structure_response,
    "finalize_answer": tool_response_ops.finalize_answer,
}


class Executor(Protocol):
    def execute(self, action: Action) -> str:
        ...
    
    async def aexecute(self, action: Action) -> str:
        ...

class ToolExecutor:
    """
    Executes actions by calling Python functions directly.
    Supports light dependency injection:
    - If a tool declares parameter 'ctx', it is injected automatically.
    """
    def __init__(self, ctx: Optional[ToolContext] = None, max_workers: int = 5):
        self.logger = get_logger(__name__)
        self.ctx = ctx or ToolContext()
        self._pool = ThreadPoolExecutor(max_workers=max_workers)

    def execute(self, action: Action) -> str:
        # Legacy sync method
        return self._execute_sync(action)

    async def aexecute(self, action: Action) -> str:
        """Asynchronous execution wrapper."""
        loop = asyncio.get_running_loop()
        try:
            # Run blocking tool in thread pool with timeout safety
            result = await asyncio.wait_for(
                loop.run_in_executor(self._pool, self._execute_sync, action),
                timeout=60.0 # Global timeout for tools
            )
            return result
        except asyncio.TimeoutError:
            self.logger.error("tool_timeout", tool_name=action.tool_name)
            return f"Error: Tool '{action.tool_name}' timed out after 60 seconds."
        except Exception as e:
            self.logger.error("tool_async_error", error=str(e))
            return f"Error executing {action.tool_name}: {str(e)}"

    def _execute_sync(self, action: Action) -> str:
        self.logger.info("executing_tool", tool_name=action.tool_name, tool_args=action.tool_args)
        tool_name = action.tool_name

        if tool_name not in TOOL_REGISTRY:
            msg = f"Error: Tool '{tool_name}' not found. Available: {list(TOOL_REGISTRY.keys())}"
            self.logger.error("tool_not_found", tool_name=tool_name)
            return msg

        func = TOOL_REGISTRY[tool_name]

        # 1. Inspect function signature to validate args (basic check)
        sig = inspect.signature(func)

        # Inject ctx if tool expects it and user didn't provide it
        tool_args = dict(action.tool_args or {})
        if "ctx" in sig.parameters and "ctx" not in tool_args:
            tool_args["ctx"] = self.ctx

        try:
            bound_args = sig.bind(**tool_args)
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

