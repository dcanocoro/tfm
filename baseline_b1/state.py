from __future__ import annotations

from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


TerminationReason = Literal["commit_answer", "step_limit", "error", "fallback_text"]


class B1State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    step_count: int
    final_answer: str | None
    termination: TerminationReason | None
    error: str | None

