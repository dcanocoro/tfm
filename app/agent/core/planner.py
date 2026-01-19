from __future__ import annotations
import json
from typing import Protocol, List, Dict, Any, Union, Literal, Optional
from pydantic import BaseModel, Field

from app.agent.core.state import AgentState, Action, StepResult
from app.agent.llm_client.llm_client import LLMClient
from app.agent.core.executor import TOOL_REGISTRY
import inspect
from app.utils.logging.logger import get_logger

logger = get_logger(__name__)


class PlanStep(BaseModel):
    kind: Literal["action", "finish"]
    action: Optional[Action] = None
    rationale: Optional[str] = None
    answer: Optional[str] = None


class Planner(Protocol):
    def plan(self, state: AgentState, recorder: Any = None) -> PlanStep:
        ...


class LLMPlanner:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    def _get_tool_signatures(self) -> str:
        sigs = []
        for name, func in TOOL_REGISTRY.items():
            sig = inspect.signature(func)
            doc = inspect.getdoc(func) or "No description."
            sigs.append(f"- {name}{sig}: {doc}")
        return "\n".join(sigs)

    def plan(self, state: AgentState, recorder: Any = None) -> PlanStep:
        tool_defs = self._get_tool_signatures()
        
        system_prompt = (
            "You are the Brain of an AI Agent.\n"
            "Your goal is to answer the user's request.\n"
            f"You have access to the following tools:\n{tool_defs}\n\n"
            "Output Format (JSON):\n"
            "Either:\n"
            "{ \"kind\": \"action\", \"tool_name\": \"...\", \"tool_args\": { ... }, \"rationale\": \"...\" }\n"
            "Or:\n"
            "{ \"kind\": \"finish\", \"answer\": \"...\", \"rationale\": \"...\" }\n\n"
            "History is provided. Do not repeat actions that have already been done successfully."
        )

        if state.belief_context:
            system_prompt += f"\n\nContext Information (Reliable Facts):\n{state.belief_context}\n"

        user_content = f"User Input: {state.input}\n\nHistory:\n"
        for i, item in enumerate(state.ledger):
            user_content += f"{i+1}. Action: {item.action.tool_name} -> Result: {item.result}\n"

        if state.scratchpad:
            user_content += f"\nScratchpad: {json.dumps(state.scratchpad, ensure_ascii=False)}\n"

        msgs = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content}
        ]

        logger.info("planning_started", input_messages=msgs)

        try:
            observer = recorder.log_event if recorder else None
            resp = self.llm.chat(msgs, observer=observer, response_format={"type": "json_object"})
            content = resp["message"].content 
            logger.info("llm_response_received", content=content)
            data = json.loads(content)
            
            # Post-process to fit PlanStep model
            if data.get("kind") == "action":
                # Extract action fields if they exist at top level
                if "tool_name" in data and "tool_args" in data:
                    data["action"] = {
                        "tool_name": data.pop("tool_name"),
                        "tool_args": data.pop("tool_args")
                    }
            return PlanStep(**data)
            
        except Exception as e:
            # Fallback for parsing errors or LLM hiccups
            logger.error("planning_failed", error=str(e))
            return PlanStep(
                kind="finish", 
                answer=f"Error in planning: {str(e)}", 
                rationale="System error fallback"
            )


