from __future__ import annotations
import hashlib
import json
from abc import ABC, abstractmethod
from typing import Any, AsyncIterator, Dict, List, Optional


class BaseAdapter(ABC):
    """Provider‑specific implementation.

    Exposes *blocking* `chat` and optional `batch` / `stream` variants.
    """

    def __init__(self, model: str, temperature: float = 0):
        self.model = model
        self.temperature = temperature

    # -------- single synchronous call ---------------------------------
    @abstractmethod
    def chat(self, messages: List[Dict[str, str]], **kwargs) -> Dict[str, Any]:
        """Must return at least: {"message": <assistant msg>, "latency": float} """

    # -------- streaming ------------------------------------------------
    async def stream(
        self, messages: List[Dict[str, str]], **kwargs
    ) -> AsyncIterator[str]:
        """Override when provider supports server‑side streaming."""
        raise NotImplementedError("Streaming not supported by this provider.")

    # -------- batch ----------------------------------------------------
    def batch(
        self, list_of_messages: List[List[Dict[str, str]]], **kwargs
    ) -> List[Dict[str, Any]]:
        """Naïve fallback → sequential. Providers can override."""
        return [self.chat(msgs, **kwargs) for msgs in list_of_messages]

    # -------- helpers --------------------------------------------------
    @staticmethod
    def hash_prompt(messages: List[Dict[str, str]]) -> str:
        """Generate stable 12‑char MD5 hash for caching/debugging."""
        return hashlib.md5(
            json.dumps(messages, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()[:12]
