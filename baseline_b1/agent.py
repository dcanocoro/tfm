from __future__ import annotations

import json
import re
from typing import Any, Callable, Literal

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

from app.llm_client.llm_client import LLMClient
from app.utils.logging.logger import get_logger

from .metrics import B1MetricsCollector
from .operators import B1Operators
from .state import B1State
from .tools import tavily_search, web_search_tool

MAX_STEPS = 15

SYSTEM_PROMPT = """Eres un agente deliberativo. Razonas usando un vocabulario epistémico explícito de siete conceptos: Question, SubQuestion, Hypothesis, Evidence, Warrant, Gap, Conflict, Assumption. Tu objetivo es producir respuestas auditables: cada conclusión debe poder trazarse a evidencia y a las hipótesis que sostiene.

Dispones de cinco operadores deliberativos:
- Frame: descompone una pregunta de usuario en pregunta canónica, subpreguntas e hipótesis falsables.
- Probe: recoge y evalúa evidencia para una subpregunta o hipótesis, indicando polaridad frente a hipótesis competidoras.
- Synthesize: integra evidencia para actualizar confianzas, generar warrants, detectar gaps y conflictos.
- Reconsider: retracta hipótesis inestables o resuelve conflictos cuando la evidencia es asimétrica.
- CommitAnswer: redacta la respuesta final consolidando hipótesis, warrants y resoluciones.

También dispones de web_search para consultas puntuales no enmarcadas como Probe.

En cada turno puedes escribir un Thought breve como contenido del mensaje. Para la Action NO escribas texto como "Action: frame_question". Debes invocar la herramienta real mediante function_call. Si escribes el nombre de la herramienta en texto pero no haces function_call, la acción no cuenta como ejecutada.

Primera preferencia operativa: salvo que la pregunta sea trivial y no requiera deliberación, empieza invocando frame_question con el texto del usuario. Cuando ya tienes evidencia suficiente para una hipótesis bien soportada y sin conflictos críticos abiertos, invoca commit_answer.

Importante: no hay verificación externa de tu estado deliberativo. Tú eres responsable de mantener coherencia entre llamadas: cita los identificadores de hipótesis y evidencia que recibiste de operadores anteriores, y pásalos íntegros a operadores posteriores. Tienes un máximo de {max_steps} pasos."""

FUNCTIONS: list[dict[str, Any]] = [
    {
        "name": "frame_question",
        "description": "Descompone la pregunta del usuario en pregunta canónica, subpreguntas, hipótesis y supuestos.",
        "parameters": {
            "type": "object",
            "properties": {"user_input": {"type": "string"}},
            "required": ["user_input"],
        },
    },
    {
        "name": "probe_target",
        "description": "Busca y evalúa evidencia para una subpregunta o hipótesis.",
        "parameters": {
            "type": "object",
            "properties": {
                "target_text": {"type": "string"},
                "target_type": {"type": "string", "enum": ["SubQuestion", "Hypothesis"]},
                "competing_hypotheses": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "uri": {"type": "string"},
                            "id": {"type": "string"},
                            "content": {"type": "string"},
                            "confidence": {"type": "number"},
                        },
                    },
                    "default": [],
                },
            },
            "required": ["target_text", "target_type"],
        },
    },
    {
        "name": "synthesize_state",
        "description": "Integra evidencia explícita para actualizar hipótesis, warrants, gaps y conflictos.",
        "parameters": {
            "type": "object",
            "properties": {
                "question_text": {"type": "string"},
                "hypotheses_with_evidence": {"type": "array", "items": {"type": "object"}, "default": []},
            },
            "required": ["question_text", "hypotheses_with_evidence"],
        },
    },
    {
        "name": "reconsider_state",
        "description": "Reconsidera conflictos e hipótesis explícitas y propone retractaciones o resoluciones.",
        "parameters": {
            "type": "object",
            "properties": {
                "conflicts": {"type": "array", "items": {"type": "object"}, "default": []},
                "hypotheses": {"type": "array", "items": {"type": "object"}, "default": []},
            },
            "required": ["conflicts", "hypotheses"],
        },
    },
    {
        "name": "commit_answer",
        "description": "Genera la respuesta final consolidada a partir del estado deliberativo explícito.",
        "parameters": {
            "type": "object",
            "properties": {
                "question_text": {"type": "string"},
                "hypotheses": {"type": "array", "items": {"type": "object"}, "default": []},
                "warrants": {"type": "array", "items": {"type": "object"}, "default": []},
                "conflicts": {"type": "array", "items": {"type": "object"}, "default": []},
                "gaps": {"type": "array", "items": {"type": "object"}, "default": []},
                "assumptions": {"type": "array", "items": {"type": "object"}, "default": []},
            },
            "required": ["question_text", "hypotheses", "warrants", "conflicts", "gaps", "assumptions"],
        },
    },
    {
        "name": "web_search",
        "description": "Busca información externa con Tavily sin estructurarla como Probe.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "max_results": {"type": "integer", "default": 3, "minimum": 1, "maximum": 5},
            },
            "required": ["query"],
        },
    },
]

TOOL_NAMES = {item["name"] for item in FUNCTIONS}
REQUIRED_ARGS_BY_TOOL = {
    str(item["name"]): set(item.get("parameters", {}).get("required", []))
    for item in FUNCTIONS
}
logger = get_logger(__name__)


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
            "name": str(message.name or message.additional_kwargs.get("name") or "tool"),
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


def _preview(value: Any, max_chars: int = 500) -> str:
    text = str(value or "")
    return text if len(text) <= max_chars else text[: max_chars - 3] + "..."


def _looks_like_textual_action(content: str) -> bool:
    lowered = content.lower()
    return "action:" in lowered or "acción:" in lowered


def _first_human_content(messages: list[BaseMessage]) -> str:
    for message in messages:
        if isinstance(message, HumanMessage):
            return str(message.content or "")
    return ""


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(raw[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _extract_textual_action(content: str) -> tuple[str, str] | None:
    pattern = re.compile(
        r"(?:^|\n)\s*(?:Action|Acci(?:o|ó|Ã³)n)\s*:\s*([A-Za-z_][A-Za-z0-9_]*)\s*(.*)",
        re.IGNORECASE | re.DOTALL,
    )
    match = pattern.search(content)
    if not match:
        return None
    return match.group(1), match.group(2).strip()


def _missing_required_args(tool_name: str, args: dict[str, Any]) -> list[str]:
    missing = []
    for key in REQUIRED_ARGS_BY_TOOL.get(tool_name, set()):
        value = args.get(key)
        if value is None or value == "":
            missing.append(key)
    return sorted(missing)


def _raw_message_to_ai_message(raw_message: Any) -> AIMessage:
    content = str(getattr(raw_message, "content", None) or "")
    function_call = getattr(raw_message, "function_call", None)
    tool_calls = getattr(raw_message, "tool_calls", None)
    additional_kwargs: dict[str, Any] = {}
    if function_call:
        additional_kwargs["function_call"] = {
            "name": function_call.name,
            "arguments": function_call.arguments,
        }
    elif tool_calls:
        first_tool_call = tool_calls[0]
        function = getattr(first_tool_call, "function", None)
        if function:
            additional_kwargs["function_call"] = {
                "name": getattr(function, "name", ""),
                "arguments": getattr(function, "arguments", "") or "{}",
            }
    return AIMessage(content=content, additional_kwargs=additional_kwargs)


class BaselineB1Agent:
    def __init__(
        self,
        max_steps: int = MAX_STEPS,
        llm: LLMClient | None = None,
        search_fn: Callable[..., list[dict[str, Any]]] = tavily_search,
    ) -> None:
        self.max_steps = max_steps
        self.llm = llm or LLMClient()
        self.collector = B1MetricsCollector()
        self.operators = B1Operators(llm=self.llm, collector=self.collector, search_fn=search_fn)
        self.search_fn = search_fn
        self.logger = logger.bind(agent="baseline_b1", max_steps=max_steps)
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(B1State)
        graph.add_node("llm_node", self._llm_node)
        graph.add_node("tool_node", self._tool_node)
        graph.add_edge(START, "llm_node")
        graph.add_conditional_edges("llm_node", self._route_from_llm, {"tool": "tool_node", "end": END})
        graph.add_conditional_edges("tool_node", self._route_from_tool, {"llm": "llm_node", "end": END})
        return graph.compile()

    def _recover_textual_action(self, ai_message: AIMessage, state: B1State) -> dict[str, Any] | None:
        content = str(ai_message.content or "")
        extracted = _extract_textual_action(content)
        if extracted is None:
            return None

        tool_name, raw_args = extracted
        if tool_name not in TOOL_NAMES:
            self.logger.warning(
                "b1_textual_action_ignored_unknown_tool",
                tool_name=tool_name,
                content_preview=_preview(content),
            )
            return None

        args = _extract_json_object(raw_args) or {}
        if tool_name == "frame_question" and not args.get("user_input"):
            args["user_input"] = _first_human_content(state["messages"])

        missing_required = _missing_required_args(tool_name, args)
        if missing_required:
            self.logger.warning(
                "b1_textual_action_not_recovered_missing_args",
                tool_name=tool_name,
                missing_required=missing_required,
                raw_args_preview=_preview(raw_args),
            )
            return None

        recovered_call = {"name": tool_name, "arguments": json.dumps(args, ensure_ascii=False)}
        ai_message.additional_kwargs["function_call"] = recovered_call
        self.logger.warning(
            "b1_textual_action_recovered_as_function_call",
            tool_name=tool_name,
            args_preview=_preview(recovered_call["arguments"]),
        )
        return recovered_call

    def _llm_node(self, state: B1State) -> dict[str, Any]:
        messages = [SystemMessage(content=SYSTEM_PROMPT.format(max_steps=self.max_steps)), *state["messages"]]
        next_step = state["step_count"] + 1
        self.logger.info(
            "b1_llm_node_start",
            step=next_step,
            history_messages=len(state["messages"]),
            termination=state.get("termination"),
        )
        response = self.llm.chat(
            [_message_to_openai(message) for message in messages],
            functions=FUNCTIONS,
            function_call="auto",
        )
        self.collector.record_llm_call(
            operator="orchestrator",
            usage=response.get("usage"),
            latency=response.get("latency"),
            internal=False,
        )
        ai_message = _raw_message_to_ai_message(response["message"])
        step_count = state["step_count"] + 1
        final_answer = state.get("final_answer")
        termination = state.get("termination")
        error = state.get("error")
        call = _get_function_call(ai_message)
        call_name = str(call.get("name")) if call else None
        content = str(ai_message.content or "")
        recovered_from_text = False
        if not call:
            call = self._recover_textual_action(ai_message, state)
            recovered_from_text = bool(call)
            call_name = str(call.get("name")) if call else None

        self.logger.info(
            "b1_llm_node_response",
            step=step_count,
            has_function_call=bool(call),
            function_name=call_name,
            recovered_from_text=recovered_from_text,
            content_preview=_preview(content),
            usage=response.get("usage"),
            latency=response.get("latency"),
        )

        if call and call.get("name") == "commit_answer":
            if step_count >= self.max_steps:
                termination = "step_limit"
                final_answer = "Step limit reached before commit_answer could be executed."
                self.logger.warning(
                    "b1_step_limit_before_commit",
                    step=step_count,
                    function_name=call.get("name"),
                )
        elif not call:
            final_answer = content
            termination = "fallback_text"
            self.logger.warning(
                "b1_fallback_text_no_function_call",
                step=step_count,
                looks_like_textual_action=_looks_like_textual_action(content),
                content_preview=_preview(content),
            )
        elif step_count >= self.max_steps:
            final_answer = str(content or "Step limit reached before the agent emitted a final answer.")
            termination = "step_limit"
            self.logger.warning(
                "b1_step_limit",
                step=step_count,
                function_name=call.get("name"),
                content_preview=_preview(content),
            )
        elif call.get("name") not in TOOL_NAMES:
            final_answer = f"Unsupported tool call: {call.get('name')}"
            termination = "error"
            error = final_answer
            self.logger.error(
                "b1_unsupported_tool_call",
                step=step_count,
                function_name=call.get("name"),
                arguments_preview=_preview(call.get("arguments")),
            )

        return {
            "messages": [ai_message],
            "step_count": step_count,
            "final_answer": final_answer,
            "termination": termination,
            "error": error,
        }

    def _tool_node(self, state: B1State) -> dict[str, Any]:
        last = state["messages"][-1]
        if not isinstance(last, AIMessage):
            raise RuntimeError("tool_node expected the last message to be an AIMessage.")
        call = _get_function_call(last)
        if not call:
            raise RuntimeError("tool_node expected a function call.")
        name = str(call.get("name") or "")
        args = _parse_json_args(str(call.get("arguments") or ""))
        self.logger.info(
            "b1_tool_node_start",
            tool_name=name,
            args_preview=_preview(json.dumps(args, ensure_ascii=False)),
        )
        trace_index = self.collector.begin_operator(name, args)
        termination = state.get("termination")
        final_answer = state.get("final_answer")
        error = state.get("error")

        try:
            observation = self._dispatch_tool(name, args)
            parsed_observation = _parse_json_args(observation)
            self.collector.finish_operator(trace_index, parsed_observation or observation)
            self.logger.info(
                "b1_tool_node_success",
                tool_name=name,
                trace_step=trace_index + 1,
                observation_preview=_preview(observation),
            )
            if name == "commit_answer":
                structured = parsed_observation.get("structured_output") if parsed_observation else None
                final_answer = str((structured or {}).get("content") or parsed_observation.get("narrative") or "")
                termination = "commit_answer"
                self.logger.info(
                    "b1_commit_answer_termination",
                    answer_word_count=len(final_answer.split()) if final_answer else 0,
                )
        except Exception as exc:
            error = str(exc)
            observation = json.dumps({"error": error}, ensure_ascii=False)
            self.collector.fail_operator(trace_index, error)
            termination = "error"
            final_answer = f"Error executing {name}: {error}"
            self.logger.error(
                "b1_tool_node_error",
                tool_name=name,
                trace_step=trace_index + 1,
                error=error,
            )

        return {
            "messages": [
                ToolMessage(
                    content=observation,
                    tool_call_id=name,
                    name=name,
                    additional_kwargs={"name": name, "args": args},
                )
            ],
            "final_answer": final_answer,
            "termination": termination,
            "error": error,
        }

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> str:
        if name == "frame_question":
            return self.operators.frame_question(user_input=str(args.get("user_input") or ""))
        if name == "probe_target":
            competing = args.get("competing_hypotheses")
            return self.operators.probe_target(
                target_text=str(args.get("target_text") or ""),
                target_type=str(args.get("target_type") or "Hypothesis"),
                competing_hypotheses=competing if isinstance(competing, list) else [],
            )
        if name == "synthesize_state":
            hypotheses = args.get("hypotheses_with_evidence")
            return self.operators.synthesize_state(
                question_text=str(args.get("question_text") or ""),
                hypotheses_with_evidence=hypotheses if isinstance(hypotheses, list) else [],
            )
        if name == "reconsider_state":
            conflicts = args.get("conflicts")
            hypotheses = args.get("hypotheses")
            return self.operators.reconsider_state(
                conflicts=conflicts if isinstance(conflicts, list) else [],
                hypotheses=hypotheses if isinstance(hypotheses, list) else [],
            )
        if name == "commit_answer":
            return self.operators.commit_answer(
                question_text=str(args.get("question_text") or ""),
                hypotheses=args.get("hypotheses") if isinstance(args.get("hypotheses"), list) else [],
                warrants=args.get("warrants") if isinstance(args.get("warrants"), list) else [],
                conflicts=args.get("conflicts") if isinstance(args.get("conflicts"), list) else [],
                gaps=args.get("gaps") if isinstance(args.get("gaps"), list) else [],
                assumptions=args.get("assumptions") if isinstance(args.get("assumptions"), list) else [],
            )
        if name == "web_search":
            query = str(args.get("query") or "").strip()
            if not query:
                raise ValueError("web_search requires a non-empty query.")
            return web_search_tool(
                query,
                max_results=int(args.get("max_results") or 3),
                collector=self.collector,
                search_fn=self.search_fn,
            )
        raise RuntimeError(f"Unsupported tool: {name}")

    def _route_from_llm(self, state: B1State) -> Literal["tool", "end"]:
        if state.get("termination"):
            self.logger.info(
                "b1_route_from_llm",
                route="end",
                reason="termination_set",
                termination=state.get("termination"),
            )
            return "end"
        last = state["messages"][-1]
        if isinstance(last, AIMessage):
            call = _get_function_call(last)
            if call and call.get("name") in TOOL_NAMES:
                self.logger.info(
                    "b1_route_from_llm",
                    route="tool",
                    function_name=call.get("name"),
                )
                return "tool"
        self.logger.info("b1_route_from_llm", route="end", reason="no_supported_function_call")
        return "end"

    def _route_from_tool(self, state: B1State) -> Literal["llm", "end"]:
        if state.get("termination"):
            self.logger.info(
                "b1_route_from_tool",
                route="end",
                termination=state.get("termination"),
            )
            return "end"
        self.logger.info("b1_route_from_tool", route="llm")
        return "llm"

    def run(self, user_message: str) -> dict[str, Any]:
        self.logger.info(
            "b1_run_start",
            message_preview=_preview(user_message),
        )
        initial_state: B1State = {
            "messages": [HumanMessage(content=user_message)],
            "step_count": 0,
            "final_answer": None,
            "termination": None,
            "error": None,
        }
        result = self.graph.invoke(initial_state)
        self.logger.info(
            "b1_run_end",
            step_count=result.get("step_count"),
            termination=result.get("termination"),
            error=result.get("error"),
            operator_sequence=self.collector.operator_sequence,
            answer_preview=_preview(result.get("final_answer")),
        )
        return result


def run_baseline_b1(user_message: str, max_steps: int = MAX_STEPS) -> dict[str, Any]:
    return BaselineB1Agent(max_steps=max_steps).run(user_message)
