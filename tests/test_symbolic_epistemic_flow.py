from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from app.agent.common.executor import ToolExecutor
from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.planning.heuristics import HeuristicTerms
from app.agent.symbolic.planning.policies import LLMPolicy
from app.agent.symbolic.symbolic_engine import SymbolicEngine
from app.tools.neural.context import ToolContext
import app.agent.symbolic.symbolic_engine as symbolic_engine_module
import app.tools.neural.deliberative.probe as probe_module


class DummyRetriever:
    def __init__(self) -> None:
        self.belief_base = None


def _session_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def _cleanup_session_files(session_id: str) -> None:
    memory_dir = Path("data/memory")
    for path in [memory_dir / f"world_{session_id}.ttl", memory_dir / f"workbench_{session_id}.ttl"]:
        if path.exists():
            path.unlink()


def _run_engine(user_input: str, session_id: str, max_steps: int = 12) -> SymbolicEngine:
    symbolic_engine_module._HAS_LLM_CLIENT = False
    engine = SymbolicEngine(DummyRetriever(), ToolExecutor(ctx=ToolContext()), max_steps=max_steps)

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


def test_llm_policy_messages_serialize_heuristic_terms() -> None:
    policy = LLMPolicy(llm_client=object())
    messages = policy._messages(
        target_goal={"goal_id": "ResolveQuestion"},
        candidate_operators=[],
        context={"heuristic_terms": HeuristicTerms(questions_open=1)},
    )
    assert '"questions_open": 1' in messages[1]["content"]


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
        assert history.count("Probe") >= 3
        assert "Synthesize" in history
        assert "Reconsider" not in history
        assert "Resolved subquestions" in answer
    finally:
        _cleanup_session_files(session_id)


def test_conflict_flow_triggers_reconsider_and_then_probes_again(monkeypatch) -> None:
    counter = {"value": 0}

    def _conflicting_search(query: str, max_results: int = 3):
        counter["value"] += 1
        if "Subquestion 1" in query or "Hypothesis 1" in query:
            return [
                {
                    "title": f"Contradictory source {counter['value']}",
                    "url": f"https://example.com/conflict/{counter['value']}",
                    "content": f"Contradictory downside evidence about {query}",
                    "score": 0.9,
                }
            ]
        return [
            {
                "title": f"Supportive source {counter['value']}",
                "url": f"https://example.com/support/{counter['value']}",
                "content": f"Supportive evidence about {query}",
                "score": 0.9,
            }
        ]

    monkeypatch.setattr(probe_module, "web_search", _conflicting_search)
    session_id = _session_id("conflict")
    try:
        _run_engine(
            "Should a small remote team choose Notion or Confluence for its internal knowledge base?",
            session_id=session_id,
            max_steps=10,
        )
        history = _history(session_id)
        assert "Reconsider" in history
        first_reconsider = history.index("Reconsider")
        assert "Probe" in history[first_reconsider + 1 :]
    finally:
        _cleanup_session_files(session_id)
