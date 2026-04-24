# llm_client.py — Facade + Plugin Registry

from __future__ import annotations
import asyncio
import logging
from abc import abstractmethod
from typing import Any, AsyncIterator, Dict, List, Optional

from app.utils.config import Settings
from app.llm_client.base_adapter import BaseAdapter
from app.llm_client.provider_registry import ProviderRegistry

settings = Settings()

_OPENAI_KEY = settings.OPENAI_API_KEY  # noqa: getattr


logger = logging.getLogger("llm_client")
logger.setLevel(logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class CostMonitor:  # simple stub — replace with real micro‑service client
    """Send usage data to an external cost‑control service (async)."""

    def __init__(self, endpoint: str):
        self.endpoint = endpoint

    async def report_usage(self, provider: str, usage: Dict[str, Any]):
        # TODO: implement HTTP call / message‑bus publish.
        logger.debug("[CostMonitor] would report → %s", {
            "provider": provider,
            "usage": usage,
        })
        # NOTE: no await I/O yet so tests remain fast.
        return None


# ---------------------------------------------------------------------
# Facade — the one object your business code interacts with
# ---------------------------------------------------------------------
class LLMClient:
    """Facade exposing chat / stream / batch through the chosen provider.

    Extra responsibilities handled here:
    • latency + usage logging
    • (future) cost‑service reporting (async fire‑and‑forget)
    • fallback handling when provider raises errors (future)
    """

    def __init__(
        self,
        provider: str = "openai",
        model: str = "gpt-4o-mini",
        temperature: float = 0,
        cost_monitor: Optional[CostMonitor] = None,
        **provider_kwargs,
    ) -> None:
        adapter_cls = ProviderRegistry.get_adapter_cls(provider)
        self._adapter: BaseAdapter = adapter_cls(model=model, temperature=temperature, **provider_kwargs)
        self._provider_name = provider
        self._cost_monitor = cost_monitor

    # ---------- single call ------------------------------------------
    def chat(self, messages: List[Dict[str, str]], observer: Optional[callable] = None, **kwargs) -> Dict[str, Any]:
        response = self._adapter.chat(messages, **kwargs)
        self._post_process(response)
        
        if observer:
            observer("llm_call", "LLMClient", {
                "provider": self._provider_name,
                "model": getattr(self._adapter, "model", None),
                "latency": response.get("latency"),
                "tokens": response.get("usage"),
                "summary": str(response["message"].content)[:200],
            })

        return response

    # ---------- single call (async) -----------------------------------
    async def achat(self, messages: List[Dict[str, str]], observer: Optional[callable] = None, **kwargs) -> Dict[str, Any]:
        response = await self._adapter.achat(messages, **kwargs)
        self._post_process(response)
        
        if observer:
            observer("llm_call", "LLMClient", {
                "provider": self._provider_name,
                "model": getattr(self._adapter, "model", None),
                "latency": response.get("latency"),
                "tokens": response.get("usage"),
                "summary": str(response["message"].content)[:200],
            })

        return response

    # ---------- batch -------------------------------------------------
    def batch(self, list_of_messages: List[List[Dict[str, str]]], **kwargs) -> List[Dict[str, Any]]:
        responses = self._adapter.batch(list_of_messages, **kwargs)
        for resp in responses:
            self._post_process(resp)
        return responses

    # ---------- streaming --------------------------------------------
    async def astream(self, messages: List[Dict[str, str]], **kwargs) -> AsyncIterator[str]:
        async for token in self._adapter.astream(messages, **kwargs):
            yield token

    # Legacy alias
    async def stream(self, messages: List[Dict[str, str]], **kwargs) -> AsyncIterator[str]:
        async for token in self.astream(messages, **kwargs):
            yield token

    # ---------- internal ---------------------------------------------
    def _post_process(self, resp: Dict[str, Any]) -> None:
        # 1. Structured log
        logger.info(
            "llm_call", extra={
                "provider": self._provider_name,
                "latency": resp.get("latency"),
                "usage": resp.get("usage"),
            }
        )
        # 2. Fire‑and‑forget usage to cost‑monitor service
        if self._cost_monitor and resp.get("usage"):
            asyncio.create_task(
                self._cost_monitor.report_usage(self._provider_name, resp["usage"])  # type: ignore[arg-type]
            )
