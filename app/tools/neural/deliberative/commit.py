from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from app.tools.neural.context import ToolContext
from app.tools.neural.deliberative.common import llm_json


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
            OPTIONAL { ?uri ex:resolution ?resolution }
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
def commit_answer(question_uri: str, ctx: Optional[ToolContext] = None) -> str:
    state = _serialize_graph(question_uri, ctx)
    answer = llm_json(
        [
            {
                "role": "system",
                "content": (
                    "Write the final answer from the epistemic graph. Use resolved subquestions, surviving hypotheses, "
                    "warrants, active assumptions, and any resolved conflicts. Return JSON only."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "state": state,
                        "schema": {"content": "string"},
                        "requirements": [
                            "Mention the resolved subquestions explicitly.",
                            "If a conflict was resolved, explain the decision taken.",
                            "Reflect the deliberative structure, not just raw evidence.",
                        ],
                    },
                    ensure_ascii=True,
                ),
            },
        ],
        ctx=ctx,
    )
    content = str(answer.get("content") or "").strip()
    if not content:
        raise ValueError("CommitAnswer requires non-empty content from the LLM.")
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
        },
        ensure_ascii=False,
    )
