from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from app.tools.neural.context import ToolContext
from app.tools.neural.deliberative.common import llm_json

logger = logging.getLogger(__name__)


def _serialize_graph(question_uri: str, ctx: Optional[ToolContext]) -> Dict[str, Any]:
    belief_base = ctx.belief_base if ctx else None
    if belief_base is None:
        return {"question": {}, "subquestions": [], "hypotheses": [], "warrants": [], "assumptions": [], "conflicts": []}
    question_rows = belief_base.select(
        f"""
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?content ?status ?questionType WHERE {{
            <{question_uri}> fin:content ?content ;
                           fin:status ?status ;
                           fin:questionType ?questionType .
        }}
        LIMIT 1
        """,
        target="workbench",
    )
    subquestions = belief_base.select(
        f"""
        PREFIX fin: <http://fin-agent.org/ontology/>
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?uri ?content ?status ?coverage WHERE {{
            ?uri a fin:EpistemicSubQuestion ;
                 fin:parentQuestion <{question_uri}> ;
                 fin:content ?content ;
                 fin:status ?status .
            OPTIONAL {{ ?uri fin:coverageDelta ?coverage }}
        }}
        ORDER BY DESC(?coverage) ?uri
        """,
        target="workbench",
    )
    hypotheses = belief_base.select(
        """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?content ?status ?confidence WHERE {
            ?uri a fin:EpistemicHypothesis ;
                 fin:content ?content ;
                 fin:status ?status .
            OPTIONAL { ?uri fin:confidence ?confidence }
        }
        ORDER BY DESC(?confidence) ?uri
        """,
        target="workbench",
    )
    warrants = belief_base.select(
        """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?rule ?strength WHERE {
            ?uri a fin:EpistemicWarrant ;
                 fin:rule ?rule ;
                 fin:strength ?strength .
        }
        ORDER BY DESC(?strength) ?uri
        """,
        target="workbench",
    )
    assumptions = belief_base.select(
        """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?content ?status WHERE {
            ?uri a fin:EpistemicAssumption ;
                 fin:content ?content ;
                 fin:status ?status .
        }
        ORDER BY ?uri
        """,
        target="workbench",
    )
    conflicts = belief_base.select(
        """
        PREFIX fin: <http://fin-agent.org/ontology/>
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?uri ?description ?status ?resolution WHERE {
            ?uri a fin:EpistemicConflict ;
                 fin:description ?description ;
                 fin:status ?status .
            OPTIONAL { ?uri fin:conflictResolution ?resolution }
        }
        ORDER BY ?uri
        """,
        target="workbench",
    )
    return {
        "question": dict(question_rows[0]) if question_rows else {},
        "subquestions": [dict(row) for row in subquestions],
        "hypotheses": [dict(row) for row in hypotheses],
        "warrants": [dict(row) for row in warrants],
        "assumptions": [dict(row) for row in assumptions],
        "conflicts": [dict(row) for row in conflicts],
    }


def _build_commit_messages(state: Dict[str, Any], retry_reason: str | None = None) -> List[Dict[str, str]]:
    system_content = (
        "Write the final answer from the epistemic graph. "
        "You must answer in Spanish. "
        "Produce a long, high-quality final answer for the user, not notes or bullet fragments. "
        "Use the best-supported surviving hypotheses, warrants, active assumptions, and any resolved conflicts. "
        "If some subquestions remain open, say so briefly without refusing to answer. "
        "Return JSON only with exactly one top-level field: content.\n\n"
        "QUALITY RULES:\n"
        "1. 'content' must be a non-empty Spanish string.\n"
        "2. The answer must be substantive, at least 180 words.\n"
        "3. It must include a direct recommendation or conclusion.\n"
        "4. It must explain the main supporting rationale.\n"
        "5. If a conflict was resolved, explain the decision taken.\n"
        "6. Mention the status of the main subquestions, even if some remain open.\n"
        "7. Do not output markdown code fences.\n"
    )
    if retry_reason:
        system_content += f"\nPrevious attempt was invalid: {retry_reason}\nReturn a valid JSON object now."
    return [
        {
            "role": "system",
            "content": system_content,
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "state": state,
                    "schema": {"content": "string"},
                    "requirements": [
                        "Start by answering the user's question directly.",
                        "Then justify the conclusion with the strongest supported hypotheses.",
                        "Explain any resolved conflict explicitly.",
                        "Close with caveats or remaining uncertainty if relevant.",
                    ],
                },
                ensure_ascii=True,
            ),
        },
    ]


def _is_commit_content_valid(content: str) -> bool:
    return bool(content and len(content.split()) >= 180)


def commit_answer(question_uri: str, ctx: Optional[ToolContext] = None) -> str:
    state = _serialize_graph(question_uri, ctx)
    if ctx is None or ctx.llm_client is None:
        raise RuntimeError("Deliberative tool requires a configured llm_client.")
    content = ""
    retry_reason: str | None = None
    last_error: Exception | None = None
    used_messages: List[Dict[str, str]] = []
    raw_answer: Dict[str, Any] = {}
    for attempt in range(2):
        try:
            used_messages = _build_commit_messages(state, retry_reason=retry_reason)
            answer = llm_json(used_messages, ctx=ctx)
            raw_answer = answer
            content = str(answer.get("content") or "").strip()
            if _is_commit_content_valid(content):
                break
            retry_reason = "content was empty or too short"
            logger.warning(
                "CommitAnswer returned invalid content on attempt %d: word_count=%d",
                attempt + 1,
                len(content.split()) if content else 0,
            )
        except Exception as exc:
            last_error = exc
            retry_reason = str(exc)
            logger.warning("CommitAnswer LLM generation failed on attempt %d: %s", attempt + 1, exc)
    if not _is_commit_content_valid(content):
        if last_error is not None:
            raise ValueError(f"CommitAnswer failed after LLM retries: {last_error}") from last_error
        raise ValueError("CommitAnswer requires non-empty long-form content from the LLM.")
    return json.dumps(
        {
            "epistemic": {
                "effects": [
                    {
                        "action": "create",
                        "concept_type": "AgentResponse",
                        "local_id": "response1",
                        "attributes": {
                            "content": content,
                            "status": "Delivered",
                            "response_type": "DirectAnswer",
                        },
                    }
                ]
            },
            "narrative": content,
            "trace": {
                "llm_calls": 2 if retry_reason else 1,
                "focus_target": {"uri": question_uri, "kind": "question"},
                "answer_preview": content[:240],
                "answer_full": content,
                "question": state.get("question", {}).get("content"),
                "best_supported_hypothesis": next(
                    (item.get("content") for item in state.get("hypotheses") or [] if item.get("status") == "Supported"),
                    None,
                ),
                "llm_prompt": used_messages,
                "llm_response": raw_answer,
            },
        },
        ensure_ascii=False,
    )
