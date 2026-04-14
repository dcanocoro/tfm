from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from app.agent.symbolic.epistemic.registry import ConflictStatus, HypothesisStatus
from app.tools.neural.context import ToolContext
from app.tools.neural.deliberative.common import llm_json


def _load_reconsider_state(ctx: Optional[ToolContext]) -> Dict[str, Any]:
    belief_base = ctx.belief_base if ctx else None
    if belief_base is None:
        return {"conflicts": [], "hypotheses": [], "assumptions": []}
    conflicts = belief_base.select(
        """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?description ?severity WHERE {
            ?uri a fin:EpistemicConflict ;
                 fin:description ?description ;
                 fin:severity ?severity ;
                 fin:status "Active" .
        }
        """,
        target="workbench",
    )
    hypotheses = belief_base.select(
        """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?content ?status WHERE {
            ?uri a fin:EpistemicHypothesis ;
                 fin:content ?content ;
                 fin:status ?status .
        }
        """,
        target="workbench",
    )
    assumptions = belief_base.select(
        """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?content WHERE {
            ?uri a fin:EpistemicAssumption ;
                 fin:content ?content ;
                 fin:status "Challenged" .
        }
        """,
        target="workbench",
    )
    return {
        "conflicts": [dict(row) for row in conflicts],
        "hypotheses": [dict(row) for row in hypotheses],
        "assumptions": [dict(row) for row in assumptions],
    }


def _fallback_reconsider(state: Dict[str, Any]) -> Dict[str, Any]:
    retractions: List[Dict[str, Any]] = []
    new_status_by_uri: Dict[str, str] = {}
    conflict_resolutions: List[Dict[str, Any]] = []
    hypotheses = state.get("hypotheses") or []
    conflicts = state.get("conflicts") or []
    if conflicts and hypotheses:
        hypothesis_uri = str(hypotheses[0]["uri"])
        retractions.append(
            {
                "uri": hypothesis_uri,
                "reason": "Conflicting evidence warrants conservative retraction.",
                "cascade": True,
            }
        )
        new_status_by_uri[hypothesis_uri] = HypothesisStatus.RETRACTED.value
        conflict_resolutions.append(
            {
                "conflict_uri": str(conflicts[0]["uri"]),
                "resolution": "Retracted the leading hypothesis pending disambiguating evidence.",
            }
        )
    return {
        "retractions": retractions,
        "new_status_by_uri": new_status_by_uri,
        "conflict_resolutions": conflict_resolutions,
    }


def reconsider_state(conflict_uri: str, ctx: Optional[ToolContext] = None) -> str:
    state = _load_reconsider_state(ctx)
    reconsideration = llm_json(
        [
            {
                "role": "system",
                "content": (
                    "Reconsider the epistemic state conservatively. Retract only when the evidence clearly warrants it. "
                    "Return JSON only."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "focus_conflict_uri": conflict_uri,
                        "state": state,
                        "schema": {
                            "retractions": [{"uri": "string", "reason": "string", "cascade": "bool"}],
                            "new_status_by_uri": {"uri": "Refuted|Retracted|Challenged"},
                            "conflict_resolutions": [{"conflict_uri": "string", "resolution": "string"}],
                        },
                    },
                    ensure_ascii=True,
                ),
            },
        ],
        ctx=ctx,
        fallback=_fallback_reconsider(state),
    )

    effects: List[Dict[str, Any]] = []
    for retraction in reconsideration.get("retractions") or []:
        uri = str(retraction.get("uri") or "")
        if not uri:
            continue
        status = reconsideration.get("new_status_by_uri", {}).get(uri, HypothesisStatus.RETRACTED.value)
        effects.append(
            {
                "action": "transition",
                "concept_ref": uri,
                "new_status": status,
                "metadata": {
                    "rationale": str(retraction.get("reason") or ""),
                    "cascade_retraction": bool(retraction.get("cascade", False)),
                    "confidence": 0.2 if status in {HypothesisStatus.REFUTED.value, HypothesisStatus.RETRACTED.value} else 0.4,
                },
                "h_contribution": 2.0,
            }
        )

    for resolution in reconsideration.get("conflict_resolutions") or []:
        conflict_target = str(resolution.get("conflict_uri") or conflict_uri)
        effects.append(
            {
                "action": "transition",
                "concept_ref": conflict_target,
                "new_status": ConflictStatus.RESOLVED.value,
                "metadata": {"resolution": str(resolution.get("resolution") or "")},
                "h_contribution": -2.0,
            }
        )

    return json.dumps(
        {
            "epistemic": {"effects": effects},
            "narrative": "Reconsideration retracted unstable claims and resolved addressed conflicts.",
        },
        ensure_ascii=False,
    )
