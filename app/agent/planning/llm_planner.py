from __future__ import annotations
import json
from typing import Protocol, List, Dict, Any, Union, Literal, Optional
from pydantic import BaseModel, Field

from app.agent.memory.state import AgentState, Action, StepResult
from app.agent.llm_client.llm_client import LLMClient
from app.agent.execution.executor import TOOL_REGISTRY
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
    
    async def aplan(self, state: AgentState, recorder: Any = None) -> PlanStep:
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

    def _build_messages(self, state: AgentState) -> List[Dict[str, str]]:
        tool_defs = self._get_tool_signatures()
        
        system_prompt = (
            "You are the Brain of an AI Agent.\n"
            "Your goal is to answer the user's request. You must be thorough.\n"
            f"You have access to the following tools:\n{tool_defs}\n\n"
            
            "RULES FOR MULTI-STEP REASONING:\n"
            "1. Analyze the User Input carefully. Identify ALL entities or questions asked.\n"
            "2. Compare with History. Have you answered ALL parts? If you have info on Microsoft but not Apple, you are NOT done.\n"
            "3. Do not assume one successful tool execution means the whole job is done.\n\n"

            "Output Format (JSON):\n"
            "{\n"
            "  \"thought_chain\": \"Step-by-step reasoning...\",\n"
            "  \"kind\": \"action\" OR \"finish\",\n"
            "  \"tool_name\": \"...\" (only if kind is action),\n"
            "  \"tool_args\": { ... },\n"
            "  \"rationale\": \"Why this specific tool now?\",\n"
            "  \"answer\": \"Your final response to the user based on the tools output\" (ONLY if kind is finish)\n"
            "}\n"
        )

        if state.belief_context:
            system_prompt += f"\n\nContext Information (Reliable Facts):\n{state.belief_context}\n"

        user_content = f"User Input: {state.input}\n\nHistory:\n"
        for i, item in enumerate(state.ledger):
            user_content += f"{i+1}. Action: {item.action.tool_name} -> Result: {str(item.result)[:500]}... \n"

        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content}
        ]

    def _parse_response(self, content: str) -> PlanStep:
        logger.info("llm_response_received", content=content)
        data = json.loads(content)
        
        if data.get("kind") == "action":
            tool_name = data.get("tool_name")
            tool_args = data.get("tool_args")
            
            if "action" in data and isinstance(data["action"], dict):
                tool_name = data["action"].get("tool_name")
                tool_args = data["action"].get("tool_args")

            data_for_pydantic = {
                "kind": "action",
                "action": {
                    "tool_name": tool_name,
                    "tool_args": tool_args
                },
                "rationale": data.get("rationale") or data.get("thought_chain")
            }
            return PlanStep(**data_for_pydantic)
        
        elif data.get("kind") == "finish":
            return PlanStep(
                kind="finish",
                answer=data.get("answer"),
                rationale=data.get("rationale") or data.get("thought_chain")
            )
        return PlanStep(kind="finish", answer="Error: Invalid response format", rationale="Fallback")

    def plan(self, state: AgentState, recorder: Any = None) -> PlanStep:
        msgs = self._build_messages(state)
        logger.info("planning_started", input_messages=msgs)

        try:
            observer = recorder.log_event if recorder else None
            resp = self.llm.chat(msgs, observer=observer, response_format={"type": "json_object"})
            return self._parse_response(resp["message"].content)
        except Exception as e:
            logger.error("planning_failed", error=str(e))
            return PlanStep(
                kind="finish", 
                answer=f"Error in planning: {str(e)}", 
                rationale="System error fallback"
            )

    async def aplan(self, state: AgentState, recorder: Any = None) -> PlanStep:
        msgs = self._build_messages(state)
        logger.info("planning_started_async", input_messages=msgs)

        try:
            observer = recorder.log_event if recorder else None
            resp = await self.llm.achat(msgs, observer=observer, response_format={"type": "json_object"})
            return self._parse_response(resp["message"].content)
        except Exception as e:
            logger.error("planning_failed_async", error=str(e))
            return PlanStep(
                kind="finish", 
                answer=f"Error in planning: {str(e)}", 
                rationale="System error fallback"
            )
