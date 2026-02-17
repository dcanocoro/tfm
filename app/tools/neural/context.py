# FILE: app/agent/tools/context.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from app.agent.common.memory.belief import BeliefBase
from app.llm_client.llm_client import LLMClient

@dataclass(frozen=True)
class ToolContext:
    belief_base: Optional[BeliefBase] = None
    llm_client: Optional[LLMClient] = None
