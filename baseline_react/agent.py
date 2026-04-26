from __future__ import annotations

import json
import time
from typing import Any, Literal

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

from app.llm_client.openai_adapter import OpenAIAdapter

from .state import ReactState
from .tools import baseline_web_search

MAX_STEPS = 8

SYSTEM_PROMPT = """Eres un agente analítico. En cada paso debes:
1. Pensar explícitamente (Thought): qué sabes, qué necesitas, qué harás.
2. Actuar (Action): buscar información o dar la respuesta final.

Cuando tengas suficiente información, emite una respuesta final estructurada que incluya:
- La conclusión principal
- Las hipótesis consideradas
- La evidencia que las soporta
- Las incertidumbres que permanecen

Tienes un máximo de {max_steps} pasos."""

FUNCTIONS: list[dict[str, Any]] = [
    {
        "name": "web_search",
        "description": "Busca información externa con Tavily.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Consulta de búsqueda."},
                "max_results": {
                    "type": "integer",
                    "description": "Número de resultados.",
                    "default": 3,
                    "minimum": 1,
                    "maximum": 5,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "finish",
        "description": "Termina la deliberación y devuelve la respuesta final.",
        "parameters": {
            "type": "object",
            "properties": {
                "answer": {"type": "string", "description": "Respuesta final estructurada."}
            },
            "required": ["answer"],
        },
    },
]


def _message_to_openai(message: BaseMessage) -> dict[str, Any]:
    if isinstance(message, SystemMessage):
        return {"role": "system", "content": str(message.content)}
    if isinstance(message, HumanMessage):
        return {"role": "user", "content": str(message.content)}
    if isinstance(message, AIMessage):
        payload: dict[str, Any] = {"role": "assistant", "content": str(message.content or "")}
        function_call = message.additional_kwargs.get("function_call")
        if function_call:
            payload["function_call"] = function_call
        return payload
    if isinstance(message, ToolMessage):
        return {
            "role": "function",
            "name": str(message.name or message.additional_kwargs.get("name") or "web_search"),
            "content": str(message.content),
        }
    raise TypeError(f"Unsupported message type: {type(message).__name__}")


def _parse_json_args(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _get_function_call(message: AIMessage) -> dict[str, Any] | None:
    value = message.additional_kwargs.get("function_call")
    return value if isinstance(value, dict) else None


class BaselineReactAgent:
    def __init__(self, max_steps: int = MAX_STEPS, llm: OpenAIAdapter | None = None) -> None:
        self.max_steps = max_steps
        self.llm = llm or OpenAIAdapter()
        self.usages: list[dict[str, Any] | None] = []
        self.llm_latencies: list[float] = []
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(ReactState)
        graph.add_node("llm_node", self._llm_node)
        graph.add_node("tool_node", self._tool_node)
        graph.add_edge(START, "llm_node")
        graph.add_conditional_edges(
            "llm_node",
            self._route_from_llm,
            {"tool": "tool_node", "end": END},
        )
        graph.add_edge("tool_node", "llm_node")
        return graph.compile()

    def _llm_node(self, state: ReactState) -> dict[str, Any]:
        messages = [
            SystemMessage(content=SYSTEM_PROMPT.format(max_steps=self.max_steps)),
            *state["messages"],
        ]
        response = self.llm.chat(
            [_message_to_openai(message) for message in messages],
            functions=FUNCTIONS,
            function_call="auto",
        )
        self.usages.append(response.get("usage"))
        self.llm_latencies.append(float(response.get("latency") or 0.0))
        raw_message = response["message"]
        content = str(getattr(raw_message, "content", None) or "")
        function_call = getattr(raw_message, "function_call", None)
        additional_kwargs: dict[str, Any] = {}
        if function_call:
            additional_kwargs["function_call"] = {
                "name": function_call.name,
                "arguments": function_call.arguments,
            }

        ai_message = AIMessage(content=content, additional_kwargs=additional_kwargs)
        step_count = state["step_count"] + 1
        final_answer = state.get("final_answer")
        termination = state.get("termination")

        call = _get_function_call(ai_message)
        if call and call.get("name") == "finish":
            args = _parse_json_args(str(call.get("arguments") or ""))
            final_answer = str(args.get("answer") or content or "")
            termination = "finish_action"
        elif not call:
            final_answer = content
            termination = "finish_action"
        elif step_count >= self.max_steps:
            final_answer = content or "Step limit reached before the agent emitted a final answer."
            termination = "step_limit"

        return {
            "messages": [ai_message],
            "step_count": step_count,
            "final_answer": final_answer,
            "termination": termination,
        }

    def _tool_node(self, state: ReactState) -> dict[str, Any]:
        last = state["messages"][-1]
        if not isinstance(last, AIMessage):
            raise RuntimeError("tool_node expected the last message to be an AIMessage.")
        call = _get_function_call(last)
        if not call or call.get("name") != "web_search":
            raise RuntimeError("tool_node expected a web_search function call.")

        args = _parse_json_args(str(call.get("arguments") or ""))
        query = str(args.get("query") or "").strip()
        if not query:
            raise ValueError("web_search requires a non-empty query.")
        max_results = int(args.get("max_results") or 3)
        observation = baseline_web_search(query, max_results=max_results)
        return {
            "messages": [
                ToolMessage(
                    content=observation,
                    tool_call_id="web_search",
                    name="web_search",
                    additional_kwargs={"name": "web_search", "query": query},
                )
            ]
        }

    def _route_from_llm(self, state: ReactState) -> Literal["tool", "end"]:
        if state.get("termination"):
            return "end"
        last = state["messages"][-1]
        if isinstance(last, AIMessage):
            call = _get_function_call(last)
            if call and call.get("name") == "web_search":
                return "tool"
        return "end"

    def run(self, user_message: str) -> dict[str, Any]:
        initial_state: ReactState = {
            "messages": [HumanMessage(content=user_message)],
            "step_count": 0,
            "final_answer": None,
            "termination": None,
        }
        return self.graph.invoke(initial_state)


def run_baseline_react(user_message: str, max_steps: int = MAX_STEPS) -> dict[str, Any]:
    return BaselineReactAgent(max_steps=max_steps).run(user_message)
