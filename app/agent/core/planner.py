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
                "Your goal is to answer the user's request. You must be thorough.\n"
                f"You have access to the following tools:\n{tool_defs}\n\n"
                
                "RULES FOR MULTI-STEP REASONING:\n"
                "1. Analyze the User Input carefully. Identify ALL entities or questions asked.\n"
                "2. Compare with History. Have you answered ALL parts? If you have info on Microsoft but not Apple, you are NOT done.\n"
                "3. Do not assume one successful tool execution means the whole job is done.\n\n"

                "Output Format (JSON):\n"
                "{\n"
                "  \"thought_chain\": \"Step-by-step check: 1. What did user ask? 2. What have I done? 3. What is missing?\",\n"
                "  \"kind\": \"action\" OR \"finish\",\n"
                "  \"tool_name\": \"...\" (only if kind is action),\n"
                "  \"tool_args\": { ... },\n"
                "  \"rationale\": \"Why this specific tool now?\"\n"
                "}\n"
                "History is provided. Do not repeat actions that have already been done successfully."
            )

            if state.belief_context:
                system_prompt += f"\n\nContext Information (Reliable Facts):\n{state.belief_context}\n"

            user_content = f"User Input: {state.input}\n\nHistory:\n"
            for i, item in enumerate(state.ledger):
                # Incluir el 'rationale' previo ayuda al modelo a no perder el hilo
                user_content += f"{i+1}. Action: {item.action.tool_name} -> Result: {str(item.result)[:500]}... \n"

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
                
                # El modelo ahora devuelve 'thought_chain', pero PlanStep no lo espera.
                # Lo ignoramos o lo metemos en rationale para depuración, pero no romperá Pydantic
                # si simplemente extraemos lo que necesitamos.
                
                if data.get("kind") == "action":
                    # Mapeo flexible para soportar si el LLM pone action dentro o fuera
                    tool_name = data.get("tool_name")
                    tool_args = data.get("tool_args")
                    
                    # Soportar anidado si el LLM se confunde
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
                
            except Exception as e:
                logger.error("planning_failed", error=str(e))
                return PlanStep(
                    kind="finish", 
                    answer=f"Error in planning: {str(e)}", 
                    rationale="System error fallback"
                )