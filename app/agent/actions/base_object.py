# app/services/agents/actions/objects.py
from typing import Protocol, List, Dict, Any, Type
from pydantic import BaseModel

class ObjectSpec(Protocol):
    def name(self) -> str: ...
    def args_model(self) -> Type[BaseModel]: ...
    def reads(self) -> List[str]: ...     # canonical input paths
    def writes(self) -> List[str]: ...    # canonical output paths
    # Optional compact grounding context for LLM verbs:
    def summarize(self, state: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]: ...

OBJECT_REGISTRY: Dict[str, ObjectSpec] = {}

def register_object(o: ObjectSpec) -> None:
    key = o.name()
    if key in OBJECT_REGISTRY:
        raise ValueError(f"Object '{key}' already registered")
    OBJECT_REGISTRY[key] = o


