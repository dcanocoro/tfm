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
        SELECT ?uri ?content ?status
               (COUNT(DISTINCT ?support) AS ?support_count)
               (COUNT(DISTINCT ?contradiction) AS ?contradict_count)
        WHERE {
            ?uri a fin:EpistemicHypothesis ;
                 fin:content ?content ;
                 fin:status ?status .
            OPTIONAL { ?uri fin:supportedBy ?support }
            OPTIONAL { ?uri fin:contradictedBy ?contradiction }
        }
        GROUP BY ?uri ?content ?status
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


def _participant_uris(conflict_uri: str, ctx: Optional[ToolContext]) -> List[str]:
    belief_base = ctx.belief_base if ctx else None
    if belief_base is None or not conflict_uri:
        return []
    rows = belief_base.select(
        f"""
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?participant WHERE {{
            <{conflict_uri}> fin:conflictBetween ?participant .
        }}
        """,
        target="workbench",
    )
    return [str(row["participant"]) for row in rows if row.get("participant")]


def _active_conflicts_for_hypothesis(hypothesis_uri: str, ctx: Optional[ToolContext]) -> List[str]:
    belief_base = ctx.belief_base if ctx else None
    if belief_base is None or not hypothesis_uri:
        return []
    rows = belief_base.select(
        f"""
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?conflict_uri WHERE {{
            ?conflict_uri a fin:EpistemicConflict ;
                          fin:status "Active" ;
                          fin:conflictBetween <{hypothesis_uri}> .
        }}
        """,
        target="workbench",
    )
    return [str(row["conflict_uri"]) for row in rows if row.get("conflict_uri")]


def _hypothesis_metrics(state: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    metrics: Dict[str, Dict[str, Any]] = {}
    for hypothesis in state.get("hypotheses") or []:
        uri = str(hypothesis.get("uri") or "")
        if not uri:
            continue
        try:
            support_count = int(float(hypothesis.get("support_count") or 0))
        except (TypeError, ValueError):
            support_count = 0
        try:
            contradict_count = int(float(hypothesis.get("contradict_count") or 0))
        except (TypeError, ValueError):
            contradict_count = 0
        metrics[uri] = {
            "content": str(hypothesis.get("content") or ""),
            "status": str(hypothesis.get("status") or ""),
            "support_count": support_count,
            "contradict_count": contradict_count,
            "net_support": support_count - contradict_count,
        }
    return metrics


def _fallback_reconsideration(conflict_uri: str, state: Dict[str, Any], ctx: Optional[ToolContext]) -> Dict[str, Any]:
    participants = _participant_uris(conflict_uri, ctx)
    if len(participants) < 2:
        return {"retractions": [], "new_status_by_uri": {}, "conflict_resolutions": []}

    metrics = _hypothesis_metrics(state)
    ranked = []
    for uri in participants:
        metric = metrics.get(uri)
        if metric is None:
            continue
        ranked.append((metric["net_support"], metric["support_count"], -metric["contradict_count"], uri, metric))
    if len(ranked) < 2:
        return {"retractions": [], "new_status_by_uri": {}, "conflict_resolutions": []}

    ranked.sort(reverse=True)
    strongest = ranked[0]
    weakest = ranked[-1]
    strongest_metric = strongest[4]
    weakest_metric = weakest[4]

    clear_asymmetry = (
        weakest_metric["contradict_count"] >= weakest_metric["support_count"] + 2
        and strongest_metric["net_support"] >= weakest_metric["net_support"] + 2
    )
    if not clear_asymmetry:
        return {"retractions": [], "new_status_by_uri": {}, "conflict_resolutions": []}

    weaker_uri = weakest[3]
    stronger_uri = strongest[3]
    reason = (
        f"Hypothesis {weaker_uri} is outweighed by contradictory evidence "
        f"({weakest_metric['contradict_count']} contra vs {weakest_metric['support_count']} support), "
        f"while {stronger_uri} remains comparatively better supported."
    )
    return {
        "retractions": [{"uri": weaker_uri, "reason": reason, "cascade": True}],
        "new_status_by_uri": {weaker_uri: HypothesisStatus.REFUTED.value},
        "conflict_resolutions": [
            {
                "conflict_uri": conflict_uri,
                "resolution": f"Resolved by refuting weaker hypothesis {weaker_uri}.",
            }
        ],
    }


def reconsider_state(conflict_uri: str, ctx: Optional[ToolContext] = None) -> str:
    state = _load_reconsider_state(ctx)
    fallback = _fallback_reconsideration(conflict_uri, state, ctx)
    messages = [
        {
            "role": "system",
            "content": (
                "Reconsider the epistemic state. "
                "When a hypothesis has at least two more contradictions than supports, and the competing hypothesis is materially better supported, refute the weaker one. "
                "Resolve conflicts decisively when the evidence asymmetry is clear because unresolved critical conflicts block completion. "
                "Return JSON only."
            ),
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "focus_conflict_uri": conflict_uri,
                    "state": state,
                    "fallback_policy": {
                        "clear_asymmetry_threshold": "contradictions >= supports + 2 and competing hypothesis net support at least 2 points higher",
                    },
                    "schema": {
                        "retractions": [{"uri": "string", "reason": "string", "cascade": "bool"}],
                        "new_status_by_uri": {"uri": "Refuted|Retracted|Challenged"},
                        "conflict_resolutions": [{"conflict_uri": "string", "resolution": "string"}],
                    },
                },
                ensure_ascii=True,
            ),
        },
    ]
    reconsideration = llm_json(messages, ctx=ctx)
    if not (reconsideration.get("retractions") or reconsideration.get("conflict_resolutions")):
        reconsideration = fallback

    effects: List[Dict[str, Any]] = []
    resolved_conflicts: set[str] = set()
    touched_hypotheses: List[str] = []
    for retraction in reconsideration.get("retractions") or []:
        uri = str(retraction.get("uri") or "")
        if not uri:
            continue
        status = reconsideration.get("new_status_by_uri", {}).get(uri, HypothesisStatus.RETRACTED.value)
        touched_hypotheses.append(uri)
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
        if not conflict_target or conflict_target in resolved_conflicts:
            continue
        resolved_conflicts.add(conflict_target)
        effects.append(
            {
                "action": "transition",
                "concept_ref": conflict_target,
                "new_status": ConflictStatus.RESOLVED.value,
                "metadata": {"resolution": str(resolution.get("resolution") or "")},
                "h_contribution": -2.0,
            }
        )

    for hypothesis_uri in touched_hypotheses:
        for related_conflict_uri in _active_conflicts_for_hypothesis(hypothesis_uri, ctx):
            if related_conflict_uri in resolved_conflicts:
                continue
            resolved_conflicts.add(related_conflict_uri)
            effects.append(
                {
                    "action": "transition",
                    "concept_ref": related_conflict_uri,
                    "new_status": ConflictStatus.RESOLVED.value,
                    "metadata": {
                        "resolution": f"Resolved after reconsidering hypothesis {hypothesis_uri}.",
                    },
                    "h_contribution": -2.0,
                }
            )

    return json.dumps(
        {
            "epistemic": {"effects": effects},
            "narrative": "Reconsideration retracted unstable claims and resolved addressed conflicts.",
            "trace": {
                "llm_calls": 1,
                "focus_target": {"uri": conflict_uri, "kind": "conflict"},
                "retractions": [
                    {
                        "uri": str(item.get("uri") or ""),
                        "reason": str(item.get("reason") or ""),
                        "new_status": reconsideration.get("new_status_by_uri", {}).get(str(item.get("uri") or ""), HypothesisStatus.RETRACTED.value),
                    }
                    for item in reconsideration.get("retractions") or []
                ],
                "resolved_conflicts": [
                    {
                        "uri": str(item.get("conflict_uri") or conflict_uri),
                        "resolution": str(item.get("resolution") or ""),
                    }
                    for item in reconsideration.get("conflict_resolutions") or []
                ],
                "llm_prompt": messages,
                "llm_response": reconsideration,
            },
        },
        ensure_ascii=False,
    )
