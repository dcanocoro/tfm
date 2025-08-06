from __future__ import annotations
from typing import  Dict

from app.utils.config import Settings
from app.services.agents.llm_client.base_adapter import BaseAdapter
from app.services.agents.llm_client.openai_adapter import OpenAIAdapter

class ProviderRegistry:
    _registry: Dict[str, type[BaseAdapter]] = {}

    @classmethod
    def register(cls, name: str, adapter_cls: type[BaseAdapter]):
        cls._registry[name] = adapter_cls

    @classmethod
    def get_adapter_cls(cls, name: str) -> type[BaseAdapter]:
        try:
            return cls._registry[name]
        except KeyError as exc:
            raise ValueError(f"Unknown provider '{name}'. Registered: {list(cls._registry)}") from exc


# Register default provider on import
ProviderRegistry.register("openai", OpenAIAdapter)
