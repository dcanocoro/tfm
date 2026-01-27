from __future__ import annotations
import time
from typing import Any, AsyncIterator, Dict, List, Optional

from app.agent.llm_client.base_adapter import BaseAdapter
from app.utils.config import settings


class OpenAIAdapter(BaseAdapter):
    """Thin wrapper around the official *openai* SDK."""

    def __init__(
        self,
        model: str = "gpt-5.2",
        temperature: float = 0,
        timeout: int = 30,
        api_key: Optional[str] = None,
    ) -> None:
        super().__init__(model, temperature)
        from openai import OpenAI, AsyncOpenAI  # local import to avoid mandatory dep if unused

        self._client = OpenAI(api_key=api_key or settings.OPENAI_API_KEY, timeout=timeout)
        self._aclient = AsyncOpenAI(api_key=api_key or settings.OPENAI_API_KEY, timeout=timeout)

    # ---------- blocking ----------------------------------------------
    def chat(
        self,
        messages: List[Dict[str, str]],
        *,
        functions: Optional[List[Dict[str, Any]]] = None,
        function_call: str = "auto",
        **kwargs,
    ) -> Dict[str, Any]:
        import logging
        start = time.perf_counter()
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                functions=functions,
                function_call=function_call if functions else None,
                **kwargs,
            )
        except Exception as e:
            logging.error("OpenAI exception: %s", str(e))
            raise

        latency = time.perf_counter() - start
        choice = resp.choices[0]
        usage_obj = getattr(resp, "usage", None)
        usage_dict = None
        if usage_obj:
            if hasattr(usage_obj, "model_dump"):
                usage_dict = usage_obj.model_dump()
            elif hasattr(usage_obj, "dict"):
                usage_dict = usage_obj.dict()
            else:
                usage_dict = dict(usage_obj) if hasattr(usage_obj, "__iter__") else usage_obj

        return {
            "raw": resp,
            "message": choice.message,
            "latency": latency,
            "usage": usage_dict,
        }

    # ---------- async -------------------------------------------------
    async def achat(
        self,
        messages: List[Dict[str, str]],
        *,
        functions: Optional[List[Dict[str, Any]]] = None,
        function_call: str = "auto",
        **kwargs,
    ) -> Dict[str, Any]:
        import logging
        start = time.perf_counter()
        try:
            resp = await self._aclient.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                functions=functions,
                function_call=function_call if functions else None,
                **kwargs,
            )
        except Exception as e:
            logging.error("OpenAI Async exception: %s", str(e))
            raise

        latency = time.perf_counter() - start
        choice = resp.choices[0]
        usage_obj = getattr(resp, "usage", None)
        usage_dict = None
        if usage_obj:
            if hasattr(usage_obj, "model_dump"):
                usage_dict = usage_obj.model_dump()
            elif hasattr(usage_obj, "dict"):
                usage_dict = usage_obj.dict()
            else:
                usage_dict = dict(usage_obj) if hasattr(usage_obj, "__iter__") else usage_obj

        return {
            "raw": resp,
            "message": choice.message,
            "latency": latency,
            "usage": usage_dict,
        }

    async def astream(self, messages: List[Dict[str, str]], **kwargs) -> AsyncIterator[str]:
        stream = await self._aclient.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            stream=True,
            **kwargs,
        )
        async for chunk in stream:
            content = chunk.choices[0].delta.content
            if content:
                yield content

    # ---------- streaming (sync - legacy) -----------------------------
    async def stream(self, messages: List[Dict[str, str]], **kwargs) -> AsyncIterator[str]:
        # Kept for compatibility, but implementation is same as astream essentially 
        # but using the sync client in a weird way? 
        # The original code was using self._client (sync) but with async for? 
        # That was likely broken or relying on some wrapper. 
        # I will replace it with astream logic for correctness if it was intended to be async.
        return self.astream(messages, **kwargs)
