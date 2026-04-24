from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.agent.common.executor import TOOL_REGISTRY, ToolExecutor
from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.knowledge_model import DELIBERATIVE_OPERATORS
from app.agent.symbolic.knowledge_model.schema import GraphTemplate, InputBinding, OperatorSpec
from app.agent.symbolic.ontology_ops.semantic_exec import SemanticExecutor
from app.agent.symbolic.planning.planner import SymbolicPlanner
from app.agent.symbolic.planning.policies import PolicyDecision
from app.agent.symbolic.symbolic_engine import SymbolicEngine
import app.agent.symbolic.symbolic_engine as symbolic_engine_module
from app.agent.symbolic.workbench.api import WorkbenchAPI
from app.agent.symbolic.workbench.snapshot import WorkbenchSnapshotBuilder
from app.tools.neural.context import ToolContext
from app.tools.neural.deliberative.commit import commit_answer
from app.tools.neural.deliberative.frame import frame_question
from app.tools.neural.deliberative.probe import probe_target
from app.tools.neural.deliberative.reconsider import reconsider_state
from app.tools.neural.deliberative.synthesize import synthesize_state
from app.tools.symbolic.response_ops import answer_directly
import app.tools.neural.deliberative.probe as probe_module


class DummyRetriever:
    def __init__(self) -> None:
        self.belief_base = None


class DummyRecorder:
    def __init__(self) -> None:
        self.events = []

    def log_event(self, event_type, component, content):
        self.events.append({"event_type": event_type, "component": component, "content": content})


class DeterministicLLM:
    def chat(self, messages, response_format=None):
        payload = self._respond(messages)
        return {"message": SimpleNamespace(content=json.dumps(payload, ensure_ascii=False))}

    def _respond(self, messages):
        system = messages[0]["content"]
        user_payload = json.loads(messages[1]["content"])

        if "epistemic frames" in system:
            user_input = user_payload["user_input"]
            lowered = user_input.lower()
            complex_question = any(token in lowered for token in ["should", "better", "vs", "versus"])
            if complex_question:
                return {
                    "canonical_question": user_input,
                    "question_type": "Evaluative",
                    "subquestions": [
                        {"content": f"Subquestion {idx}: {user_input}", "priority": float(5 - idx)}
                        for idx in range(1, 4)
                    ],
                    "hypotheses": [
                        {"content": f"Hypothesis {idx}: {user_input}", "initial_confidence": 0.45 - ((idx - 1) * 0.05)}
                        for idx in range(1, 4)
                    ],
                    "assumptions": [{"content": "The answer should be grounded in explicit evidence.", "defeasible": True}],
                }
            return {
                "canonical_question": user_input,
                "question_type": "Factual",
                "subquestions": [{"content": f"What directly answers: {user_input}?", "priority": 5.0}],
                "hypotheses": [{"content": f"A specific verifiable fact directly answers '{user_input}'.", "initial_confidence": 0.45}],
                "assumptions": [{"content": "The answer should be grounded in explicit evidence.", "defeasible": True}],
            }

        if "Evaluate one evidence item" in system:
            result = user_payload["result"]
            hypotheses = user_payload["competing_hypotheses"]
            first_hypothesis = hypotheses[0]["uri"] if hypotheses else ""
            text = f"{result.get('title') or ''}. {result.get('content') or ''}".strip()
            polarity = "contradicts" if "contradict" in text.lower() or "downside" in text.lower() else "supports"
            payload = {
                "content": text,
                "source": result.get("url"),
                "relevance": float(result.get("score") or 0.8),
                "coverage_delta": 0.8,
                "polarity_per_hypothesis": [],
            }
            if first_hypothesis:
                payload["polarity_per_hypothesis"].append(
                    {
                        "hypothesis_uri": first_hypothesis,
                        "polarity": polarity,
                        "strength": 0.8 if polarity == "supports" else 0.7,
                    }
                )
            return payload

        if "Synthesize the epistemic state" in system:
            state = user_payload["state"]
            assessments = []
            warrants = []
            gaps = []
            conflicts = []
            for hypothesis in state.get("hypotheses") or []:
                evidence = hypothesis.get("evidence") or []
                supports = [item for item in evidence if item.get("supports")]
                contradicts = [item for item in evidence if item.get("contradicts")]
                if supports and contradicts:
                    assessments.append(
                        {
                            "uri": hypothesis["uri"],
                            "new_confidence": 0.45,
                            "rationale": "Evidence is mixed and unresolved.",
                        }
                    )
                    conflicts.append(
                        {
                            "description": f"Conflicting evidence remains around hypothesis: {hypothesis.get('content')}",
                            "between": [item["e"] for item in (supports[:1] + contradicts[:1]) if item.get("e")],
                            "severity": "Critical",
                        }
                    )
                elif supports:
                    assessments.append(
                        {
                            "uri": hypothesis["uri"],
                            "new_confidence": 0.82,
                            "rationale": "Evidence converges in favor of the hypothesis.",
                        }
                    )
                    warrants.append(
                        {
                            "content": f"The cited evidence supports: {hypothesis.get('content')}",
                            "connects_evidence": [item["e"] for item in supports[:3] if item.get("e")],
                            "connects_hypothesis": hypothesis["uri"],
                            "strength": 0.82,
                        }
                    )
                elif contradicts:
                    assessments.append(
                        {
                            "uri": hypothesis["uri"],
                            "new_confidence": 0.2,
                            "rationale": "Available evidence weighs against the hypothesis.",
                        }
                    )
                else:
                    assessments.append(
                        {
                            "uri": hypothesis["uri"],
                            "new_confidence": float(hypothesis.get("confidence") or 0.4),
                            "rationale": "No evidence yet; more probing is needed.",
                        }
                    )
                    gaps.append(
                        {
                            "description": f"Missing evidence to assess hypothesis: {hypothesis.get('content')}",
                            "blocks_hypothesis": hypothesis["uri"],
                            "criticality": "Important",
                        }
                    )
            return {
                "hypothesis_assessments": assessments,
                "warrants": warrants,
                "gaps": gaps,
                "conflicts": conflicts,
            }

        if "Reconsider the epistemic state" in system:
            state = user_payload["state"]
            conflicts = state.get("conflicts") or []
            hypotheses = state.get("hypotheses") or []
            if not conflicts or not hypotheses:
                return {"retractions": [], "new_status_by_uri": {}, "conflict_resolutions": []}
            hypothesis_uri = str(hypotheses[0]["uri"])
            conflict_uri = str(conflicts[0]["uri"])
            return {
                "retractions": [
                    {
                        "uri": hypothesis_uri,
                        "reason": "Conflicting evidence warrants retraction.",
                        "cascade": True,
                    }
                ],
                "new_status_by_uri": {hypothesis_uri: "Retracted"},
                "conflict_resolutions": [
                    {
                        "conflict_uri": conflict_uri,
                        "resolution": "Retracted the unstable hypothesis pending stronger evidence.",
                    }
                ],
            }

        if "Write the final answer from the epistemic graph" in system:
            state = user_payload["state"]
            question = state.get("question") or {}
            supported = [item for item in state.get("hypotheses") or [] if item.get("status") == "Supported"]
            lines = [f"Answer: {question.get('content') or ''}".strip()]
            if supported:
                lines.append(f"Best-supported hypothesis: {supported[0].get('content')}")
            if state.get("subquestions"):
                lines.append("Resolved subquestions:")
                for item in state["subquestions"][:3]:
                    lines.append(f"- {item.get('content')} [{item.get('status')}]")
            if "QUALITY RULES" in system:
                long_answer = (
                    "\n".join(lines)
                    + "\n\n"
                    + "La respuesta final debe ser clara y directa desde el inicio. En este caso, la conclusion se apoya en la "
                    "hipotesis mejor respaldada por la evidencia disponible en el grafo epistemico. Esa hipotesis no solo tiene "
                    "apoyo explicito, sino que ademas sobrevive al contraste con alternativas menos solidas o mas inciertas. "
                    "Por ello, la recomendacion final no debe presentarse como una simple posibilidad, sino como la mejor "
                    "conclusion alcanzable con la evidencia reunida durante la deliberacion.\n\n"
                    + "Tambien es importante explicar por que esa conclusion resulta preferible. Los warrants conectan la evidencia "
                    "con la hipotesis principal y permiten justificar la respuesta de forma razonada. Cuando existen conflictos, "
                    "la explicacion debe dejar claro como se resolvieron y por que ciertas lineas argumentales quedaron debilitadas "
                    "o descartadas. Eso convierte la respuesta final en una conclusion explicativa, no solo en una frase breve.\n\n"
                    + "Por ultimo, la salida debe reflejar el estado de las subpreguntas y las incertidumbres residuales. Si alguna "
                    "subpregunta sigue abierta, eso no impide dar una respuesta util, pero si conviene mencionarlo como cautela. "
                    "En conjunto, la respuesta final para el usuario debe ser suficientemente larga, estructurada y justificada, "
                    "dejando clara la conclusion principal y el soporte epistemico que la sostiene."
                )
                return {"content": long_answer}
            return {"content": "\n".join(lines)}

        raise AssertionError(f"Unexpected prompt: {system}")


class EmptyCommitLLM(DeterministicLLM):
    def _respond(self, messages):
        system = messages[0]["content"]
        if "Write the final answer from the epistemic graph" in system:
            return {"content": ""}
        return super()._respond(messages)


class RetryCommitLLM(DeterministicLLM):
    def __init__(self) -> None:
        self.commit_attempts = 0

    def _respond(self, messages):
        system = messages[0]["content"]
        if "Write the final answer from the epistemic graph" in system:
            self.commit_attempts += 1
            if self.commit_attempts == 1:
                return {"content": ""}
            long_answer = (
                "La mejor respuesta, en este contexto, es optar por la alternativa respaldada por la evidencia mas solida. "
                "La conclusion principal es que la decision debe apoyarse en la hipotesis mejor sustentada y en la forma en que "
                "se resolvieron los conflictos detectados durante la deliberacion. La evidencia disponible favorece una recomendacion "
                "clara y no una simple enumeracion de posibilidades. "
                "Los elementos mas fuertes del grafo epistemico muestran que la hipotesis superviviente concentra el mayor apoyo y "
                "que los conflictos previos fueron resueltos explicitamente en el workbench. Eso permite construir una respuesta final "
                "coherente, explicando no solo la conclusion sino tambien por que otras alternativas quedaron debilitadas o retractadas. "
                "Ademas, las subpreguntas principales pueden mencionarse como parte de la justificacion, indicando cuales quedaron mejor "
                "cubiertas y cuales siguen abiertas. "
                "En terminos practicos, la recomendacion final debe exponerse de forma directa al principio, seguida de una explicacion "
                "de los warrants, de la hipotesis mejor soportada y de las cautelas que siguen vigentes. Si hubo conflicto resuelto, "
                "debe indicarse que la decision se tomo favoreciendo la linea argumental con mejor respaldo empírico. "
                "Por tanto, la respuesta final para el usuario debe ser extensa, clara y razonada, dejando constancia de la conclusion, "
                "de sus fundamentos y de las incertidumbres residuales sin bloquear la entrega de una recomendacion util."
            )
            return {"content": long_answer}
        return super()._respond(messages)


def _session_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def _cleanup_session_files(session_id: str) -> None:
    memory_dir = Path("data/memory")
    for path in [memory_dir / f"world_{session_id}.ttl", memory_dir / f"workbench_{session_id}.ttl"]:
        if path.exists():
            path.unlink()


def _run_engine(user_input: str, session_id: str, max_steps: int = 12) -> SymbolicEngine:
    engine = SymbolicEngine(
        DummyRetriever(),
        ToolExecutor(ctx=ToolContext(llm_client=DeterministicLLM())),
        max_steps=max_steps,
    )

    async def _consume() -> None:
        async for _ in engine.astream_loop(user_input, session_id=session_id):
            pass

    asyncio.run(_consume())
    return engine


def _history(session_id: str) -> list[str]:
    belief_base = BeliefBase(session_id=session_id)
    rows = belief_base.select(
        """
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?op ?idx WHERE {
            ?ctx ex:hasExecutionStep ?step .
            ?step ex:operatorId ?op ; ex:stepIndex ?idx .
        }
        ORDER BY ASC(?idx)
        """,
        target="workbench",
    )
    return [row["op"] for row in rows]


def _answer(session_id: str) -> str | None:
    belief_base = BeliefBase(session_id=session_id)
    return belief_base.select_one(
        """
        PREFIX ex: <http://fin-agent.org/memory/>
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?content WHERE {
            ?s a ex:Session ; ex:hasAnswer ?a .
            ?a a fin:AgentResponse ; fin:answerContent ?content .
        }
        LIMIT 1
        """,
        variable="content",
        target="world",
    )


def _supportive_search_factory():
    counter = {"value": 0}

    def _supportive_search(query: str, max_results: int = 3):
        counter["value"] += 1
        return [
            {
                "title": f"Supportive source {counter['value']}",
                "url": f"https://example.com/support/{counter['value']}",
                "content": f"Supportive evidence about {query}",
                "score": 0.92,
            }
        ]

    return _supportive_search


class InvalidPolicy:
    async def adecide(self, candidate_operators, context):
        return PolicyDecision(kind="action", operator_id="MissingOperator", why="Invalid on purpose.")


class FinishPolicy:
    async def adecide(self, candidate_operators, context):
        return PolicyDecision(kind="finish", answer="unused", why="Invalid on purpose.")


class AskUserPolicy:
    async def adecide(self, candidate_operators, context):
        return PolicyDecision(kind="ask_user", answer="unused", why="Invalid on purpose.")


def test_simple_factual_flow_runs_in_four_steps(monkeypatch) -> None:
    monkeypatch.setattr(probe_module, "web_search", _supportive_search_factory())
    session_id = _session_id("fact")
    try:
        _run_engine("What is the capital of Portugal?", session_id=session_id, max_steps=8)
        history = _history(session_id)
        answer = _answer(session_id) or ""
        assert history == ["Frame", "Probe", "Synthesize", "CommitAnswer"]
        assert "Resolved subquestions" in answer
    finally:
        _cleanup_session_files(session_id)


def test_evaluative_flow_uses_multiple_probes_without_reconsider(monkeypatch) -> None:
    monkeypatch.setattr(probe_module, "web_search", _supportive_search_factory())
    session_id = _session_id("eval")
    try:
        _run_engine(
            "Should a small remote team choose Notion or Confluence for its internal knowledge base?",
            session_id=session_id,
            max_steps=12,
        )
        history = _history(session_id)
        answer = _answer(session_id) or ""
        assert len(history) >= 6
        assert history.count("Probe") >= 2
        assert "Synthesize" in history
        assert "Reconsider" not in history
        assert "Resolved subquestions" in answer
    finally:
        _cleanup_session_files(session_id)


def test_planner_selects_reconsider_when_active_conflict_exists() -> None:
    session_id = _session_id("conflict")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    wb_api.set_latest_user_message("Should a small remote team choose Notion or Confluence?")
    wb_api.create_concept(
        "EpistemicQuestion",
        "q1",
        {
            "content": "Should a small remote team choose Notion or Confluence?",
            "status": "Open",
            "questionType": "Evaluative",
        },
    )
    wb_api.create_concept(
        "EpistemicConflict",
        "c1",
        {
            "description": "Conflicting evidence remains unresolved.",
            "severity": "Critical",
            "status": "Active",
        },
    )
    try:
        result = asyncio.run(SymbolicPlanner(belief_base).aplan())
        assert result.kind == "action"
        assert result.selected_operator is not None
        assert result.selected_operator.id == "Reconsider"
    finally:
        _cleanup_session_files(session_id)


def test_planner_fails_on_invalid_policy_decision() -> None:
    session_id = _session_id("planner")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    wb_api.set_latest_user_message("What is the capital of Portugal?")
    try:
        WorkbenchSnapshotBuilder(belief_base).build()
        result = asyncio.run(SymbolicPlanner(belief_base, policy=InvalidPolicy()).aplan())
        assert result.kind == "fail"
        assert result.answer == "invalid policy decision"
    finally:
        _cleanup_session_files(session_id)


def test_planner_normalizes_finish_policy_decision_to_fail() -> None:
    session_id = _session_id("finish_policy")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    wb_api.set_latest_user_message("What is the capital of Portugal?")
    try:
        result = asyncio.run(SymbolicPlanner(belief_base, policy=FinishPolicy()).aplan())
        assert result.kind == "fail"
        assert result.answer == "invalid policy decision"
    finally:
        _cleanup_session_files(session_id)


def test_planner_normalizes_ask_user_policy_decision_to_fail() -> None:
    session_id = _session_id("ask_user_policy")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    wb_api.set_latest_user_message("What is the capital of Portugal?")
    try:
        result = asyncio.run(SymbolicPlanner(belief_base, policy=AskUserPolicy()).aplan())
        assert result.kind == "fail"
        assert result.answer == "invalid policy decision"
    finally:
        _cleanup_session_files(session_id)


def test_planner_fails_without_deliberative_context() -> None:
    session_id = _session_id("noctx")
    belief_base = BeliefBase(session_id=session_id)
    try:
        result = asyncio.run(SymbolicPlanner(belief_base).aplan())
        assert result.kind == "fail"
        assert result.answer == "No deliberative context initialized."
    finally:
        _cleanup_session_files(session_id)


def test_planner_build_state_reads_history_and_sufficiency_once(monkeypatch) -> None:
    session_id = _session_id("state")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    wb_api.set_latest_user_message("What is the capital of Portugal?")
    wb_api.append_execution_step("Frame")
    wb_api.create_concept(
        "EpistemicQuestion",
        "q1",
        {
            "content": "What is the capital of Portugal?",
            "status": "Answered",
            "questionType": "Factual",
        },
    )
    hypothesis_uri = wb_api.create_concept(
        "EpistemicHypothesis",
        "h1",
        {
            "content": "Lisbon is the capital of Portugal.",
            "status": "Supported",
            "confidence": 0.95,
        },
    )
    query_uri = belief_base.select_one(
        """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?q WHERE {
            ?q a fin:EpistemicQuestion ;
               fin:content "What is the capital of Portugal?" .
            FILTER NOT EXISTS { ?q a fin:EpistemicSubQuestion }
        } LIMIT 1
        """,
        variable="q",
        target="workbench",
    )
    wb_api.link_concepts(query_uri, "fin:answeredBy", hypothesis_uri)
    planner = SymbolicPlanner(belief_base)
    calls = {"count": 0}
    original_evaluate = planner.sufficiency_evaluator.evaluate

    def _counting_evaluate(base):
        calls["count"] += 1
        return original_evaluate(base)

    monkeypatch.setattr(planner.sufficiency_evaluator, "evaluate", _counting_evaluate)
    try:
        state = planner._build_state()
        assert state.execution_history == ["Frame"]
        assert state.sufficiency is not None
        assert calls["count"] == 1
    finally:
        _cleanup_session_files(session_id)


def test_planner_uses_finalizer_from_candidates_when_sufficient() -> None:
    session_id = _session_id("finalizer")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    question_uri = wb_api.create_concept(
        "EpistemicQuestion",
        "q1",
        {
            "content": "What is the capital of Portugal?",
            "status": "Answered",
            "questionType": "Factual",
        },
    )
    hypothesis_uri = wb_api.create_concept(
        "EpistemicHypothesis",
        "h1",
        {
            "content": "Lisbon is the capital of Portugal.",
            "status": "Supported",
            "confidence": 0.95,
        },
    )
    wb_api.link_concepts(question_uri, "fin:answeredBy", hypothesis_uri)
    try:
        result = asyncio.run(SymbolicPlanner(belief_base).aplan())
        assert result.kind == "action"
        assert result.selected_operator is not None
        assert result.selected_operator.id == "CommitAnswer"
    finally:
        _cleanup_session_files(session_id)


def test_planner_fails_when_sufficient_but_no_finalizer_candidate_exists() -> None:
    session_id = _session_id("nofinalizer")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    question_uri = wb_api.create_concept(
        "EpistemicQuestion",
        "q1",
        {
            "content": "What is the capital of Portugal?",
            "status": "Answered",
            "questionType": "Factual",
        },
    )
    hypothesis_uri = wb_api.create_concept(
        "EpistemicHypothesis",
        "h1",
        {
            "content": "Lisbon is the capital of Portugal.",
            "status": "Supported",
            "confidence": 0.95,
        },
    )
    wb_api.link_concepts(question_uri, "fin:answeredBy", hypothesis_uri)
    try:
        planner = SymbolicPlanner(
            belief_base,
            operators=[op for op in DELIBERATIVE_OPERATORS if op.id != "CommitAnswer"],
        )
        result = asyncio.run(planner.aplan())
        assert result.kind == "fail"
        assert result.answer == "No finalizer available after sufficiency was reached."
    finally:
        _cleanup_session_files(session_id)


def test_frame_question_requires_llm_client() -> None:
    with pytest.raises(RuntimeError, match="llm_client"):
        frame_question("What is the capital of Portugal?", ctx=ToolContext())


def test_probe_target_requires_external_web_search(monkeypatch) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="TAVILY_API_KEY"):
        probe_target(
            target_uri="urn:test:target",
            target_text="What is the capital of Portugal?",
            target_type="EpistemicSubQuestion",
            ctx=ToolContext(llm_client=DeterministicLLM()),
        )


def test_deliberative_tools_fail_without_llm_client() -> None:
    with pytest.raises(RuntimeError, match="llm_client"):
        synthesize_state("urn:test:question", ctx=ToolContext())
    with pytest.raises(RuntimeError, match="llm_client"):
        reconsider_state("urn:test:conflict", ctx=ToolContext())
    with pytest.raises(RuntimeError, match="llm_client"):
        commit_answer("urn:test:question", ctx=ToolContext())


def test_commit_answer_retries_when_llm_returns_empty_content() -> None:
    session_id = _session_id("commit_retry")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    question_uri = wb_api.create_concept(
        "EpistemicQuestion",
        "q1",
        {
            "content": "What is the capital of Portugal?",
            "status": "Answered",
            "questionType": "Factual",
        },
    )
    hypothesis_uri = wb_api.create_concept(
        "EpistemicHypothesis",
        "h1",
        {
            "content": "Lisbon is the capital of Portugal.",
            "status": "Supported",
            "confidence": 0.95,
        },
    )
    wb_api.link_concepts(question_uri, "fin:answeredBy", hypothesis_uri)
    try:
        llm = RetryCommitLLM()
        payload = json.loads(commit_answer(question_uri, ctx=ToolContext(llm_client=llm, belief_base=belief_base)))
        content = payload["epistemic"]["effects"][0]["attributes"]["content"]
        assert llm.commit_attempts == 2
        assert len(content.split()) >= 180
    finally:
        _cleanup_session_files(session_id)


def test_answer_directly_uses_question_context_and_web_context() -> None:
    class ResponseOpsLLM:
        def chat(self, messages, response_format=None):
            payload = messages[1]["content"]
            return {"message": SimpleNamespace(content=payload)}

    result = answer_directly(
        user_text="What is the capital of Portugal?",
        question_context="Root question: What is the capital of Portugal?",
        web_context="Source: https://example.com\nLisbon is the capital of Portugal.",
        ctx=ToolContext(llm_client=ResponseOpsLLM()),
    )
    content = result["content"]
    assert "Portugal" in content
    assert "capital" in content.lower()


def test_symbolic_engine_constructs_semantic_executor_without_extractor(monkeypatch) -> None:
    session_id = _session_id("engine_ctor")
    captured = {}
    original_executor = symbolic_engine_module.SemanticExecutor

    class CapturingExecutor:
        def __init__(self, tool_executor, belief_base):
            captured["tool_executor"] = tool_executor
            captured["belief_base"] = belief_base
            self._delegate = original_executor(tool_executor, belief_base)

        async def execute_operator(self, operator):
            return await self._delegate.execute_operator(operator)

    monkeypatch.setattr(symbolic_engine_module, "SemanticExecutor", CapturingExecutor)
    monkeypatch.setattr(probe_module, "web_search", _supportive_search_factory())

    try:
        _run_engine("What is the capital of Portugal?", session_id=session_id, max_steps=8)
        assert "tool_executor" in captured
        assert "belief_base" in captured
    finally:
        _cleanup_session_files(session_id)


def test_semantic_executor_rejects_unknown_binding_strategy() -> None:
    session_id = _session_id("binding")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    wb_api.set_latest_user_message("hello")
    executor = SemanticExecutor(ToolExecutor(ctx=ToolContext(llm_client=DeterministicLLM())), belief_base)
    operator = OperatorSpec(
        id="BadBinding",
        description="invalid binding strategy",
        tool_name="frame_question",
        precondition="ASK {}",
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?user_input WHERE {
                ?m a <http://fin-agent.org/ontology/UserMessage> ;
                   ex:text ?user_input .
            }
            LIMIT 1
        """,
        argument_query_target="workbench",
        inputs=[InputBinding(query_variable="user_input", arg_name="user_input", strategy="BOGUS")],
        output_template=GraphTemplate(root_class="fin:EpistemicQuestion"),
        output_contract="epistemic",
        merge_policy="workbench",
    )
    try:
        result = asyncio.run(executor.execute_operator(operator))
        assert result.startswith("Binding Error:")
    finally:
        _cleanup_session_files(session_id)


def test_semantic_executor_frame_summary_contains_question_and_hypothesis_semantics() -> None:
    session_id = _session_id("frame_semantics")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    wb_api.set_latest_user_message("What is the capital of Portugal?")
    executor = SemanticExecutor(ToolExecutor(ctx=ToolContext(llm_client=DeterministicLLM())), belief_base)
    operator = next(op for op in DELIBERATIVE_OPERATORS if op.id == "Frame")
    try:
        result = asyncio.run(executor.execute_operator(operator))
        assert result
        summary = executor.last_execution_summary
        created = summary["epistemic_delta"]["created"]
        labels = [item["label"] for item in created]
        assert any("What is the capital of Portugal?" in label for label in labels)
        assert any("A specific verifiable fact directly answers" in label for label in labels)
        assert 'Frame: "What is the capital of Portugal?"' in summary["narrative"]
    finally:
        _cleanup_session_files(session_id)


def test_semantic_executor_flags_probe_weak_signal_when_only_duplicates_are_found(monkeypatch) -> None:
    session_id = _session_id("probe_weak")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    subquestion_uri = wb_api.create_concept(
        "EpistemicSubQuestion",
        "sq1",
        {
            "content": "What directly answers: What is the capital of Portugal??",
            "status": "Open",
            "questionType": "Factual",
            "priority": 5.0,
            "coverageDelta": 0.0,
        },
    )
    evidence_uri = wb_api.create_concept(
        "EpistemicEvidence",
        "e_existing",
        {
            "content": "Existing evidence",
            "source": "https://example.com/support/1",
            "relevance": 0.9,
            "coverageDelta": 0.8,
            "strength": 0.8,
            "modality": "Document",
            "status": "Assessed",
            "description": "Existing evidence",
        },
    )
    wb_api.link_concepts(evidence_uri, "fin:supportsHypothesis", subquestion_uri)
    executor = SemanticExecutor(ToolExecutor(ctx=ToolContext(llm_client=DeterministicLLM())), belief_base)
    operator = next(op for op in DELIBERATIVE_OPERATORS if op.id == "Probe")
    monkeypatch.setattr(
        probe_module,
        "web_search",
        lambda query, max_results=3: [
            {
                "title": "Existing source",
                "url": "https://example.com/support/1",
                "content": "Duplicate content",
                "score": 0.9,
            }
        ],
    )
    monkeypatch.setattr(probe_module, "_source_exists", lambda source_url, ctx: True)
    try:
        result = asyncio.run(executor.execute_operator(operator))
        assert result
        summary = executor.last_execution_summary
        assert "probe_weak_signal" in summary["diagnostics"]
        assert "llm_not_invoked" in summary["diagnostics"]
        assert summary["tool_summary"]["status"] == "silent_degradation"
    finally:
        _cleanup_session_files(session_id)


def test_symbolic_engine_records_semantic_story_events(monkeypatch) -> None:
    monkeypatch.setattr(probe_module, "web_search", _supportive_search_factory())
    session_id = _session_id("story")
    recorder = DummyRecorder()
    engine = SymbolicEngine(
        DummyRetriever(),
        ToolExecutor(ctx=ToolContext(llm_client=DeterministicLLM())),
        max_steps=8,
    )

    async def _consume() -> None:
        async for _ in engine.astream_loop("What is the capital of Portugal?", session_id=session_id, recorder=recorder):
            pass

    try:
        asyncio.run(_consume())
        framed = next(event for event in recorder.events if event["event_type"] == "question_framed")
        selected = next(event for event in recorder.events if event["event_type"] == "operator_selected")
        finished = next(event for event in recorder.events if event["event_type"] == "operator_finished" and event["content"]["operator_id"] == "Probe")
        assert 'Frame: "What is the capital of Portugal?"' in framed["content"]["summary"]
        assert "Actuará sobre" in selected["content"]["summary"]
        diagnostics = finished["content"]["artifacts"]["diagnostics"]
        assert isinstance(diagnostics, list)
        created_items = framed["content"]["artifacts"]["created_items"]
        assert any("Portugal" in item["label"] for item in created_items)
    finally:
        _cleanup_session_files(session_id)


def test_probe_narrative_uses_target_text_and_coverage(monkeypatch) -> None:
    monkeypatch.setattr(probe_module, "web_search", _supportive_search_factory())
    session_id = _session_id("probe_text")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    subquestion_uri = wb_api.create_concept(
        "EpistemicSubQuestion",
        "sq1",
        {
            "content": "What directly answers: What is the capital of Portugal?",
            "status": "Open",
            "questionType": "Factual",
            "priority": 5.0,
            "coverageDelta": 0.0,
        },
    )
    hypothesis_uri = wb_api.create_concept(
        "EpistemicHypothesis",
        "h1",
        {
            "content": "Lisbon is the capital of Portugal.",
            "status": "Open",
            "confidence": 0.4,
        },
    )
    executor = SemanticExecutor(ToolExecutor(ctx=ToolContext(llm_client=DeterministicLLM())), belief_base)
    operator = next(op for op in DELIBERATIVE_OPERATORS if op.id == "Probe")
    try:
        asyncio.run(executor.execute_operator(operator))
        summary = executor.last_execution_summary
        assert 'for "What directly answers: What is the capital of Portugal?"' in summary["narrative"]
        binding = summary["binding_summary"]["focus_target"]
        assert binding["content"] == "What directly answers: What is the capital of Portugal?"
        assert binding["coverage_before"] == 0.0
        target_transition = next(item for item in summary["epistemic_delta"]["transitioned"] if item["uri"] == subquestion_uri)
        assert target_transition["to"] in {"Open", "PartiallyAnswered", "Answered"}
        assert float(target_transition["coverage_delta"]) >= 0.0
    finally:
        _cleanup_session_files(session_id)


def test_synthesize_narrative_describes_real_effects(monkeypatch) -> None:
    session_id = _session_id("synth_story")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    question_uri = wb_api.create_concept(
        "EpistemicQuestion",
        "q1",
        {"content": "What is the capital of Portugal?", "status": "Open", "questionType": "Factual"},
    )
    hypothesis_uri = wb_api.create_concept(
        "EpistemicHypothesis",
        "h1",
        {"content": "Lisbon is the capital of Portugal.", "status": "Open", "confidence": 0.45},
    )
    original_tool = TOOL_REGISTRY["synthesize_state"]

    def _synthetic_synthesize(question_uri: str):
        return json.dumps(
            {
                "epistemic": {
                    "effects": [
                        {
                            "action": "transition",
                            "concept_ref": hypothesis_uri,
                            "new_status": "Supported",
                            "metadata": {"confidence": 0.82, "rationale": "Evidence converges in favor of the hypothesis."},
                        },
                        {
                            "action": "create",
                            "concept_type": "EpistemicWarrant",
                            "local_id": "w1",
                            "attributes": {"rule": "The cited evidence supports Lisbon.", "domain": "deliberative", "strength": 0.82, "defeasible": True},
                        },
                        {
                            "action": "create",
                            "concept_type": "EpistemicGap",
                            "local_id": "g1",
                            "attributes": {"description": "Need more evidence for alternatives.", "criticality": "Important", "status": "Open"},
                        },
                        {
                            "action": "create",
                            "concept_type": "EpistemicConflict",
                            "local_id": "c1",
                            "attributes": {"description": "Alternative claims remain weaker.", "severity": "Critical", "status": "Active"},
                        },
                        {
                            "action": "transition",
                            "concept_ref": question_uri,
                            "new_status": "Answered",
                            "metadata": {},
                        },
                    ]
                },
                "trace": {
                    "llm_calls": 1,
                    "focus_target": {"uri": question_uri, "kind": "question"},
                    "hypothesis_assessments": [{"uri": hypothesis_uri, "new_confidence": 0.82, "rationale": "Evidence converges in favor of the hypothesis."}],
                    "warrants": ["The cited evidence supports Lisbon."],
                    "gaps": ["Need more evidence for alternatives."],
                    "conflicts": ["Alternative claims remain weaker."],
                    "question_status": "Answered",
                },
            }
        )

    monkeypatch.setitem(TOOL_REGISTRY, "synthesize_state", _synthetic_synthesize)
    executor = SemanticExecutor(ToolExecutor(ctx=ToolContext(llm_client=DeterministicLLM())), belief_base)
    operator = next(op for op in DELIBERATIVE_OPERATORS if op.id == "Synthesize")
    try:
        asyncio.run(executor.execute_operator(operator))
        narrative = executor.last_execution_summary["narrative"]
        assert "Synthesize:" in narrative
        assert "Lisbon is the capital of Portugal." in narrative
        assert "Open→Supported" in narrative
        assert "+1 warrant" in narrative
        assert "question Open→Answered" in narrative
    finally:
        monkeypatch.setitem(TOOL_REGISTRY, "synthesize_state", original_tool)
        _cleanup_session_files(session_id)


def test_reconsider_narrative_describes_resolution(monkeypatch) -> None:
    session_id = _session_id("reconsider_story")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    conflict_uri = wb_api.create_concept(
        "EpistemicConflict",
        "c1",
        {"description": "Conflicting evidence remains unresolved.", "severity": "Critical", "status": "Active"},
    )
    hypothesis_uri = wb_api.create_concept(
        "EpistemicHypothesis",
        "h1",
        {"content": "Hypothesis 1", "status": "Supported", "confidence": 0.8},
    )
    original_tool = TOOL_REGISTRY["reconsider_state"]

    def _synthetic_reconsider(conflict_uri: str):
        return json.dumps(
            {
                "epistemic": {
                    "effects": [
                        {
                            "action": "transition",
                            "concept_ref": hypothesis_uri,
                            "new_status": "Retracted",
                            "metadata": {"rationale": "contradicted by e1,e2", "confidence": 0.2},
                        },
                        {
                            "action": "transition",
                            "concept_ref": conflict_uri,
                            "new_status": "Resolved",
                            "metadata": {"resolution": "Resolved after retracting the weaker claim."},
                        },
                    ]
                },
                "trace": {
                    "llm_calls": 1,
                    "focus_target": {"uri": conflict_uri, "kind": "conflict"},
                    "retractions": [{"uri": hypothesis_uri, "reason": "contradicted by e1,e2", "new_status": "Retracted"}],
                    "resolved_conflicts": [{"uri": conflict_uri, "resolution": "Resolved after retracting the weaker claim."}],
                },
            }
        )

    monkeypatch.setitem(TOOL_REGISTRY, "reconsider_state", _synthetic_reconsider)
    executor = SemanticExecutor(ToolExecutor(ctx=ToolContext(llm_client=DeterministicLLM())), belief_base)
    operator = next(op for op in DELIBERATIVE_OPERATORS if op.id == "Reconsider")
    try:
        asyncio.run(executor.execute_operator(operator))
        narrative = executor.last_execution_summary["narrative"]
        assert "Reconsider:" in narrative
        assert "conflict Active→Resolved" in narrative
        assert "Hypothesis 1 Supported→Retracted" in narrative
        assert 'rationale="contradicted by e1,e2"' in narrative
    finally:
        monkeypatch.setitem(TOOL_REGISTRY, "reconsider_state", original_tool)
        _cleanup_session_files(session_id)


def test_commit_answer_keeps_preview_and_full_text_separate() -> None:
    session_id = _session_id("commit_preview")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    question_uri = wb_api.create_concept(
        "EpistemicQuestion",
        "q1",
        {"content": "What is the capital of Portugal?", "status": "Answered", "questionType": "Factual"},
    )
    hypothesis_uri = wb_api.create_concept(
        "EpistemicHypothesis",
        "h1",
        {"content": "Lisbon is the capital of Portugal.", "status": "Supported", "confidence": 0.95},
    )
    wb_api.link_concepts(question_uri, "fin:answeredBy", hypothesis_uri)
    executor = SemanticExecutor(ToolExecutor(ctx=ToolContext(llm_client=DeterministicLLM())), belief_base)
    operator = next(op for op in DELIBERATIVE_OPERATORS if op.id == "CommitAnswer")
    try:
        asyncio.run(executor.execute_operator(operator))
        tool_summary = executor.last_execution_summary["tool_summary"]
        assert tool_summary["answer_preview"]
        assert tool_summary["answer_full"]
        assert len(tool_summary["answer_preview"]) < len(tool_summary["answer_full"])
        assert executor.last_execution_summary["narrative"].startswith("CommitAnswer: ")
    finally:
        _cleanup_session_files(session_id)


def test_semantic_executor_aborts_when_epistemic_effect_application_fails(monkeypatch) -> None:
    session_id = _session_id("effects")
    belief_base = BeliefBase(session_id=session_id)
    executor = SemanticExecutor(ToolExecutor(ctx=ToolContext(llm_client=DeterministicLLM())), belief_base)

    def _broken_effect_tool():
        return json.dumps(
            {
                "epistemic": {
                    "effects": [
                        {
                            "action": "create",
                            "concept_type": "MissingConceptType",
                            "local_id": "broken1",
                            "attributes": {"content": "broken"},
                        }
                    ]
                },
                "narrative": "broken",
            }
        )

    monkeypatch.setitem(TOOL_REGISTRY, "broken_epistemic_tool", _broken_effect_tool)
    operator = OperatorSpec(
        id="BrokenEffects",
        description="broken epistemic effects",
        tool_name="broken_epistemic_tool",
        precondition="ASK {}",
        argument_query="SELECT * WHERE {}",
        inputs=[],
        output_template=GraphTemplate(root_class="fin:EpistemicQuestion"),
        output_contract="epistemic",
        merge_policy="workbench",
    )

    try:
        result = asyncio.run(executor.execute_operator(operator))
        assert result.startswith("Lifting Error:")
    finally:
        TOOL_REGISTRY.pop("broken_epistemic_tool", None)
        _cleanup_session_files(session_id)


def test_semantic_executor_rejects_unsupported_output_contract() -> None:
    session_id = _session_id("unsupported_contract")
    belief_base = BeliefBase(session_id=session_id)
    wb_api = WorkbenchAPI(belief_base)
    wb_api.ensure_context()
    wb_api.set_latest_user_message("hello")
    executor = SemanticExecutor(ToolExecutor(ctx=ToolContext(llm_client=DeterministicLLM())), belief_base)
    operator = OperatorSpec(
        id="LegacyLift",
        description="legacy non-epistemic operator",
        tool_name="frame_question",
        precondition="ASK {}",
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?user_input WHERE {
                ?m a <http://fin-agent.org/ontology/UserMessage> ;
                   ex:text ?user_input .
            }
            LIMIT 1
        """,
        argument_query_target="workbench",
        inputs=[InputBinding(query_variable="user_input", arg_name="user_input", strategy="UNIQUE")],
        output_template=GraphTemplate(root_class="fin:EpistemicQuestion"),
        output_contract="graph",
        merge_policy="workbench",
    )
    try:
        result = asyncio.run(executor.execute_operator(operator))
        assert result.startswith("Unsupported Output Contract:")
    finally:
        _cleanup_session_files(session_id)


def test_tool_registry_excludes_removed_investor_profile_persistence_tool() -> None:
    assert "persist_investor_profile" not in TOOL_REGISTRY
