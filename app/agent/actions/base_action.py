from __future__ import annotations
from typing import Any, Dict, List, Optional, Protocol, Type, Callable
from pydantic import BaseModel

from app.agent.actions.base_object import ObjectSpec, OBJECT_REGISTRY, register_object
from app.agent.actions.base_verb import VerbSpec, VERB_REGISTRY, register_verb

# -------- Single-unit Action protocol --------


class ActionSpec(Protocol):
    def full_name(self) -> str: ...         # "verb.object"
    def verb(self) -> str: ...              # "verb"
    def obj(self) -> str: ...               # "object"
    def args_model(self) -> Type[BaseModel]: ...
    def reads(self) -> List[str]: ...
    def writes(self) -> List[str]: ...
    # Optional preconditions, same mini-DSL as today (exists:, len>=:, or callable)
    def preconditions(self) -> List[str]: ...
    def summarize(self, state: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]: ...
    def execute(self, state: Dict[str, Any], args: Dict[str, Any], tools: Dict[str, Any]) -> Dict[str, Any]: ...


# Central map: "verb.object" -> ActionSpec
ACTION_REGISTRY: Dict[str, ActionSpec] = {}


def get_action_key(verb: str, obj: str) -> str:
    return f"{verb}.{obj}"


def register_action(action: ActionSpec, *, expose_as_verb_object: bool = True) -> None:
    key = action.full_name()  # e.g., "generate.answer"
    if key in ACTION_REGISTRY:
        raise ValueError(f"Action '{key}' already registered")
    ACTION_REGISTRY[key] = action

    if not expose_as_verb_object:
        return

    # ---- Compatibility layer: expose as ObjectSpec + VerbSpec so the rest of the system "sees" it ----
    vname, oname = action.verb(), action.obj()

    # If object doesn't exist, register a thin object that defers to the action
    if oname not in OBJECT_REGISTRY:
        class _ActionBackedObject:
            def name(self) -> str: return oname
            def args_model(self):   return action.args_model()
            def reads(self):        return action.reads()
            def writes(self):       return action.writes()
            def summarize(self, state, args): return action.summarize(state, args)
        register_object(_ActionBackedObject())

    # If verb doesn't exist, register a thin verb that only “supports” this object and delegates execute
    if vname not in VERB_REGISTRY:
        class _ActionBackedVerb:
            name = vname
            capability_tags = ["action-unit"]
            risk_tier = "low"

            def supports(self, obj: ObjectSpec) -> bool:
                return obj.name() == oname

            def preconditions(self, obj: ObjectSpec, args: Dict[str, Any]) -> List[str]:
                return action.preconditions()

            def execute(self, obj: ObjectSpec, state: Dict[str, Any], args: Dict[str, Any], tools: Dict[str, Any]) -> Dict[str, Any]:
                return action.execute(state, args, tools)
        register_verb(_ActionBackedVerb())  # idempotent if somebody registers a richer verb later
