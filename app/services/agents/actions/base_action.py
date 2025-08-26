# app/services/agents/actions/base_action.py
# DEPRECATED: kept only for eval_precond & get_by_path helpers and legacy shim.

from __future__ import annotations
from typing import Any, Callable, Dict, Tuple, Union, Protocol, List

# ---------- Errors ----------
class CapabilityError(RuntimeError): ...
class PreconditionError(RuntimeError): ...
class ActionNotFound(RuntimeError): ...

# ---------- Minimal AgentState Protocol ----------
class HasState(Protocol):
    def get(self, key: str, default: Any = None) -> Any: ...
    def __getitem__(self, key: str) -> Any: ...
    def __setitem__(self, key: str, value: Any) -> None: ...

# ---------- Small helpers ----------
def get_by_path(state: HasState, path: str) -> Any:
    node: Any = state
    for part in path.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return None
    return node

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

# ---- Legacy stubs (do not use in new code)
class Action: ...
class ActionSpec: ...
class ActionRegistry:
    def __init__(self): self._specs = {}
    def register(self, spec): self._specs[spec.name] = spec
    def get(self, name): return self._specs[name]
    def list_names(self) -> List[str]: return list(self._specs.keys())

ACTION_REGISTRY = ActionRegistry()  # only for old code calling into shims
