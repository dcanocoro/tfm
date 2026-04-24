from __future__ import annotations

import asyncio
import inspect
import json
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, Optional, Protocol

from app.agent.common.memory.state import Action
from app.tools.neural.context import ToolContext
from app.tools.neural.deliberative import (
    commit_answer,
    frame_question,
    probe_target,
    reconsider_state,
    synthesize_state,
)
from app.utils.logging.logger import get_logger

TOOL_REGISTRY: Dict[str, Callable] = {
    "frame_question": frame_question,
    "probe_target": probe_target,
    "synthesize_state": synthesize_state,
    "reconsider_state": reconsider_state,
    "commit_answer": commit_answer,
}


class Executor(Protocol):
    def execute(self, action: Action) -> str:
        ...

    async def aexecute(self, action: Action) -> str:
        ...


class ToolExecutor:
    """Execute symbolic tools with optional context injection."""

    def __init__(self, ctx: Optional[ToolContext] = None, max_workers: int = 5):
        self.logger = get_logger(__name__)
        self.ctx = ctx or ToolContext()
        self._pool = ThreadPoolExecutor(max_workers=max_workers)

    def execute(self, action: Action) -> str:
        return self._execute_sync(action)

    async def aexecute(self, action: Action) -> str:
        loop = asyncio.get_running_loop()
        try:
            return await asyncio.wait_for(
                loop.run_in_executor(self._pool, self._execute_sync, action),
                timeout=90.0,
            )
        except asyncio.TimeoutError:
            self.logger.error("tool_timeout", tool_name=action.tool_name)
            return f"Error: Tool '{action.tool_name}' timed out after 90 seconds."
        except Exception as exc:
            self.logger.error("tool_async_error", error=str(exc))
            return f"Error executing {action.tool_name}: {exc}"

    def _execute_sync(self, action: Action) -> str:
        self.logger.debug("executing_tool", tool_name=action.tool_name, tool_args=action.tool_args)
        tool_name = action.tool_name
        if tool_name not in TOOL_REGISTRY:
            msg = f"Error: Tool '{tool_name}' not found. Available: {list(TOOL_REGISTRY.keys())}"
            self.logger.error("tool_not_found", tool_name=tool_name)
            return msg

        func = TOOL_REGISTRY[tool_name]
        sig = inspect.signature(func)
        tool_args = dict(action.tool_args or {})
        if "ctx" in sig.parameters and "ctx" not in tool_args:
            tool_args["ctx"] = self.ctx

        try:
            bound_args = sig.bind(**tool_args)
            bound_args.apply_defaults()
        except TypeError as exc:
            self.logger.error("tool_argument_error", error=str(exc))
            return f"Error calling {tool_name}: {exc}"

        try:
            result = func(*bound_args.args, **bound_args.kwargs)
            if isinstance(result, str):
                self.logger.debug("tool_execution_success", tool_name=tool_name, result_preview=result[:100])
                return result

            json_result = json.dumps(result, default=str, ensure_ascii=False)
            self.logger.debug("tool_execution_success", tool_name=tool_name, result_preview=json_result[:100])
            return json_result
        except Exception as exc:
            self.logger.error("tool_execution_failed", tool_name=tool_name, error=str(exc))
            return f"Error executing {tool_name}: {exc}"
