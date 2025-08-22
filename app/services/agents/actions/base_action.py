from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple, Protocol, Union
from pydantic import BaseModel, ValidationError
import time

# ---------- Errors ----------
class CapabilityError(RuntimeError): ...
class PreconditionError(RuntimeError): ...
class ActionNotFound(RuntimeError): ...

# ---------- Minimal AgentState Protocol (avoid circular imports) ----------
class HasState(Protocol):
    def get(self, key: str, default: Any = None) -> Any: ...
    def __getitem__(self, key: str) -> Any: ...
    def __setitem__(self, key: str, value: Any) -> None: ...

# ---------- Small helpers ----------
def get_by_path(state: HasState, path: str) -> Any:
    """Safely read dotted path, e.g. 'working_memory.raw_financials'."""
    node: Any = state
    for part in path.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return None
    return node

# A tiny declarative precondition “DSL” (keep it simple & extensible):
# - "exists:working_memory.raw_financials"
# - "len>=:slots.tickers:2"   -> len(get(path)) >= 2
Precond = Union[str, Callable[[HasState, Dict[str, Any]], Tuple[bool, str]]]

def eval_precond(state: HasState, args: Dict[str, Any], pre: Precond) -> Tuple[bool, str]:
    if callable(pre):
        return pre(state, args)
    if pre.startswith("exists:"):
        path = pre.split(":", 1)[1]
        ok = get_by_path(state, path) not in (None, [], {}, "")
        return ok, f"exists({path})"
    if pre.startswith("len>=:"):
        _, rest = pre.split("len>=:", 1)
        path, threshold = rest.rsplit(":", 1)
        val = get_by_path(state, path)
        try:
            ok = isinstance(val, (list, dict, str)) and len(val) >= int(threshold)
        except Exception:
            ok = False
        return ok, f"len({path})>={threshold}"
    return False, f"unknown_precondition:{pre}"

# ---------- Action & Spec ----------
@dataclass
class Action:
    # Identity
    name: str                   # e.g. "search.web"
    version: str = "v1"

    # Instruction context
    args: Dict[str, Any] = field(default_factory=dict)
    state_refs: List[str] = field(default_factory=list)  # dotted paths only

    # Traceability
    rationale: str = ""
    confidence: float = 0.0
    source: str = ""            # "llm" | "rule" | "policy"
    trace_id: str = ""

    # Controls
    needs_confirmation: bool = False
    idempotent: bool = False
    safe: bool = True

# Typed args via Pydantic (each action provides its own model)
ArgsModel = type[BaseModel]

@dataclass
class ActionSpec:
    name: str
    description: str
    args_model: ArgsModel
    executor: Callable[[Dict[str, Any]], Dict[str, Any]]   # receives {"state","args","tools"}
    category: str = "generic"

    # Planning hooks (for *future* intelligence, used today for validation & filtering)
    requires: List[Precond] = field(default_factory=list)   # preconditions over state/args
    produces: List[str] = field(default_factory=list)       # dotted paths likely set in state
    capability_tags: List[str] = field(default_factory=list)  # e.g. ["web_search"]
    risk_tier: str = "low"                                  # low|medium|high
    estimated_latency_ms: int = 50
    estimated_cost_tokens: int = 0
    version: str = "v1"
    deprecated: bool = False

    # Optional future hooks (RL/optimization):
    # def estimate_utility(self, state, args) -> float: pass  # Not implemented now

    def validate_args(self, args: Dict[str, Any]) -> BaseModel:
        return self.args_model.model_validate(args)

    def check_preconditions(self, state: HasState, args: Dict[str, Any]) -> List[str]:
        notes: List[str] = []
        for pre in self.requires:
            ok, msg = eval_precond(state, args, pre)
            notes.append(msg)
            if not ok:
                raise PreconditionError(f"Precondition failed: {msg}")
        return notes

# ---------- Registry ----------
class ActionRegistry:
    def __init__(self):
        self._specs: Dict[str, ActionSpec] = {}

    def register(self, spec: ActionSpec):
        if spec.name in self._specs:
            raise ValueError(f"Action '{spec.name}' already registered")
        self._specs[spec.name] = spec

    def get(self, name: str) -> ActionSpec:
        try:
            return self._specs[name]
        except KeyError as e:
            raise ActionNotFound(name) from e

    def list_names(self) -> List[str]:
        return list(self._specs.keys())

ACTION_REGISTRY = ActionRegistry()