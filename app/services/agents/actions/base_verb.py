# app/services/agents/actions/verbs.py
from typing import Protocol, List, Dict, Any, Type
from pydantic import BaseModel

class VerbSpec(Protocol):
    name: str                         # "query" | "compute" | "generate" | ...
    capability_tags: List[str]
    risk_tier: str                    # "low" | "medium" | "high"

    # Can this verb operate on the given object?
    def supports(self, obj: "ObjectSpec") -> bool: ...

    # Cheap feasibility: derive preconditions from object (and optionally args).
    def preconditions(self, obj: "ObjectSpec", args: Dict[str, Any]) -> List[str]: ...

    # The mechanics: perform read -> act -> write
    def execute(self, obj: "ObjectSpec", state: Dict[str, Any], args: Dict[str, Any], tools: Dict[str, Any]) -> Dict[str, Any]: ...

VERB_REGISTRY: Dict[str, VerbSpec] = {}

def register_verb(v: VerbSpec) -> None:
    if v.name in VERB_REGISTRY:
        raise ValueError(f"Verb '{v.name}' already registered")
    VERB_REGISTRY[v.name] = v
