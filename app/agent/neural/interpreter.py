from __future__ import annotations
import logging
import json
from typing import Optional, Dict, Any, List

from app.agent.common.memory.state import AgentState, AgentViewState
from app.llm_client.llm_client import LLMClient
from app.utils.logging.logger import get_logger

logger = get_logger(__name__)

class StateInterpreter:
    """
    Service responsible for generating real-time XAI explanations 
    of the agent's internal state.
    """
    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client
        # We can use a smaller model if configured, but for now we reuse the client.
        # Ideally, we would select a specific "fast" model alias here.

    async def ainterpret(self, state: AgentState) -> AgentViewState:
        """
        Analyzes the current state and returns a structured "view" 
        of what the agent is seeing/thinking.
        """
        try:
            prompt = self._build_prompt(state)
            
            # Request JSON mode from LLM
            # Using achat instead of non-existent agenerate_json
            response = await self.llm.achat(
                messages=[
                    {"role": "system", "content": "You are an XAI (Explainable AI) module. Your job is to interpret the agent's internal state and explain it to the user in a structured format."},
                    {"role": "user", "content": prompt}
                ],
                response_format={"type": "json_object"}
            )
            
            response_content = response["message"].content
            
            if isinstance(response_content, str):
                data = json.loads(response_content)
            else:
                data = response_content

            # Validate with Pydantic
            view = AgentViewState(**data)
            return view

        except Exception as e:
            logger.error("xai_interpretation_failed", error=str(e))
            # Fallback to empty view to not block execution
            return AgentViewState(
                summary="Processing...",
                attention_focus=[],
                confidence_level=0.5,
                hypothesis="Analyzing..."
            )

    def _build_prompt(self, state: AgentState) -> str:
        """Constructs the prompt focused on the most recent activity."""
        
        # 0. Workbench Snapshot (Priority)
        wb_context = ""
        if state.workbench_snapshot:
            import json
            wb_context = f"Workbench State:\n{json.dumps(state.workbench_snapshot, indent=2)}\n"

        # 1. Last Action Summary
        last_step = state.ledger[-1] if state.ledger else None
        last_action_str = "None (Start of session)"
        if last_step:
            last_action_str = f"Action: {last_step.action.tool_name}, Result: {str(last_step.result)[:300]}..."

        # 2. Context (User Input)
        user_input = state.input

        prompt = f"""
            Analyze the current situation of the agent.
            
            Context:
            User Request: "{user_input}"
            {wb_context}
            Last Action Execution: {last_action_str}

            Task:
            Provide a JSON object with the following fields:
            1. "summary": A brief, narrative sentence explaining what just happened and what it implies.
            2. "attention_focus": A list of 1-3 specific entities, keywords, or data points the agent should be paying attention to right now based on the last result.
            3. "confidence_level": A float between 0.0 and 1.0 indicating how confident the agent is in its progress.
            4. "hypothesis": A short sentence stating the current working hypothesis or next logical step expectation.

            Output purely standard JSON.
            """
        return prompt
