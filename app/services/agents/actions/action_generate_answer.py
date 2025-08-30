# app/services/ag ents/actions/action_generate_answer.py
from __future__ import annotations
from typing import Any, Dict, List, Type
from pydantic import BaseModel

from app.services.agents.agent_state import AgentState
from app.services.agents.llm_client.llm_client import LLMClient
from app.utils.logging.logger import get_logger

from app.services.agents.actions.base_object import OBJECT_REGISTRY, ObjectSpec, register_object
from app.services.agents.actions.base_verb import VERB_REGISTRY, VerbSpec, register_verb

logger = get_logger(__name__)

# -------- Object: "answer" --------
class AnswerArgs(BaseModel):
    # keep empty for now; extend later (style, length, persona, etc.)
    pass

class AnswerObject(ObjectSpec):
    def name(self) -> str: return "answer"
    def args_model(self) -> Type[BaseModel]: return AnswerArgs
    def reads(self) -> List[str]:  return ["inputs.conversation"]
    def writes(self) -> List[str]: return ["volatile.working_memory.generated.answer", "derived.answer"]

    def summarize(self, state: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
        conv = state.get("inputs", {}).get("conversation", []) or []
        last_user_msg = conv[-1]["content"] if conv else ""
        return {"last_user_msg": last_user_msg}

register_object(AnswerObject())

# -------- Verb: "generate" --------
class GenerateVerb(VerbSpec):
    name = "generate"
    capability_tags = ["llm"]
    risk_tier = "low"

    def supports(self, obj: ObjectSpec) -> bool:
        return obj.name() == "answer"

    def preconditions(self, obj: ObjectSpec, args: Dict[str, Any]) -> List[str]:
        # If you want a stricter check later: return ["len>=:inputs.conversation:1"]
        return []

    def execute(self, obj: ObjectSpec, state: AgentState, args: Dict[str, Any], tools: Dict[str, Any]) -> Dict[str, Any]:
        logger.info("verb.generate(object=answer):start")

        
        working_memory = state.get("volatile", {}).get("working_memory", {})

        messages = [
            {"role": "system", "content": "You are a helpful assistant. Answer succinctly."},
            {"role": "system", "content": f"Below you can find the context produced by previous tool execution: {working_memory}"},
            {"role": "user",   "content": last_user_msg},
        ]

        conversation = state.get("inputs", {}).get("conversation", []) or []
        last_user_msg = conversation[-1]["content"] if conversation else ""

        messages = [
            {"role": "system", "content": "You are a helpful assistant. Answer succinctly."},
            {"role": "user",   "content": last_user_msg},
        ]

        llm = LLMClient()
        resp = llm.chat(messages)
        text = getattr(resp.get("message"), "content", "") or ""

        # Scratch: volatile working memory
        state.setdefault("volatile", {}).setdefault("working_memory", {}) \
             .setdefault("generated", {})["answer"] = text

        # Persist the final artifact (handles provenance, timestamps, rev tie)
        state.set_answer(text)

        logger.info("verb.generate(object=answer):end")
        return {"type": "step", "text": text}
    

register_verb(GenerateVerb())

# ---- Legacy shim (optional)
LEGACY_ACTION = "generate.answer"
def legacy_exec_generate_answer(state: AgentState, args: Dict[str, Any]) -> Dict[str, Any]:
    gen = VERB_REGISTRY["generate"]
    ans = OBJECT_REGISTRY["answer"]
    return gen.execute(ans, state, args or {}, tools={})
