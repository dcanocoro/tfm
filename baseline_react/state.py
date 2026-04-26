from __future__ import annotations

from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


TerminationReason = Literal["finish_action", "step_limit"]


class ReactState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    step_count: int
    final_answer: str | None
    termination: TerminationReason | None
