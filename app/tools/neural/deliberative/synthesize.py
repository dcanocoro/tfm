from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from app.agent.symbolic.epistemic.registry import ConflictSeverity, ConflictStatus, GapCriticality, GapStatus, HypothesisStatus, QuestionStatus
from app.tools.neural.context import ToolContext
from app.tools.neural.deliberative.common import clamp, llm_json


def _load_state(ctx: Optional[ToolContext]) -> Dict[str, Any]:
    belief_base = ctx.belief_base if ctx else None
    if belief_base is None:
        return {"hypotheses": [], "questions": []}

    hypotheses = belief_base.select(
        """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?content ?confidence ?status WHERE {
            ?uri a fin:EpistemicHypothesis ;
                 fin:content ?content ;
                 fin:status ?status .
            OPTIONAL { ?uri fin:confidence ?confidence }
        }
        """,
        target="workbench",
    )
    questions = belief_base.select(
        """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?status WHERE {
            ?uri a fin:EpistemicQuestion ;
                 fin:status ?status .
        }
        """,
        target="workbench",
    )
    by_hypothesis: List[Dict[str, Any]] = []
    for row in hypotheses:
        uri = str(row["uri"])
        evidence_rows = belief_base.select(
            f"""
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?e ?content ?relevance ?source ?supports ?contradicts WHERE {{
                ?e a fin:EpistemicEvidence ;
                   fin:content ?content .
                OPTIONAL {{ ?e fin:relevance ?relevance }}
                OPTIONAL {{ ?e fin:sourceUrl ?source }}
                OPTIONAL {{ ?e fin:supportsHypothesis <{uri}> . BIND(true AS ?supports) }}
                OPTIONAL {{ ?e fin:contradictsHypothesis <{uri}> . BIND(true AS ?contradicts) }}
                FILTER(BOUND(?supports) || BOUND(?contradicts))
            }}
            """,
            target="workbench",
        )
        by_hypothesis.append(
            {
                "uri": uri,
                "content": row.get("content"),
                "confidence": float(row.get("confidence") or 0.0),
                "status": row.get("status"),
                "evidence": [dict(item) for item in evidence_rows],
            }
        )
    return {"hypotheses": by_hypothesis, "questions": [dict(row) for row in questions]}


def _escape_sparql_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _warrant_exists(rule: str, ctx: Optional[ToolContext]) -> bool:
    belief_base = ctx.belief_base if ctx else None
    if belief_base is None or not rule:
        return False
    escaped = _escape_sparql_string(rule)
    query = f"""
    PREFIX fin: <http://fin-agent.org/ontology/>
    ASK {{ ?w a fin:EpistemicWarrant ; fin:rule "{escaped}" . }}
    """
    return bool(belief_base.ask(query, target="workbench"))


def _gap_exists(description: str, ctx: Optional[ToolContext]) -> bool:
    belief_base = ctx.belief_base if ctx else None
    if belief_base is None or not description:
        return False
    escaped = _escape_sparql_string(description)
    query = f"""
    PREFIX fin: <http://fin-agent.org/ontology/>
    ASK {{ ?g a fin:EpistemicGap ; fin:description "{escaped}" . }}
    """
    return bool(belief_base.ask(query, target="workbench"))


def _conflict_exists(between_uris: List[str], ctx: Optional[ToolContext]) -> bool:
    belief_base = ctx.belief_base if ctx else None
    if belief_base is None or len(between_uris) < 2:
        return False
    uri_a, uri_b = between_uris[0], between_uris[1]
    query = f"""
    PREFIX fin: <http://fin-agent.org/ontology/>
    ASK {{
        ?c a fin:EpistemicConflict ;
           fin:status "Active" ;
           fin:conflictBetween <{uri_a}> ;
           fin:conflictBetween <{uri_b}> .
    }}
    """
    return bool(belief_base.ask(query, target="workbench"))


def synthesize_state(question_uri: str, ctx: Optional[ToolContext] = None) -> str:
    state = _load_state(ctx)
    synthesis = llm_json(
        [
            {
                "role": "system",
                "content": (
                    "Synthesize the epistemic state. Emit domain-specific warrants, honest gaps, and real conflicts. "
                    "Return JSON only."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "question_uri": question_uri,
                        "state": state,
                        "schema": {
                            "hypothesis_assessments": [{"uri": "string", "new_confidence": "float", "rationale": "string"}],
                            "warrants": [{"content": "string", "connects_evidence": ["uri"], "connects_hypothesis": "uri", "strength": "float"}],
                            "gaps": [{"description": "string", "blocks_hypothesis": "uri", "criticality": "Blocking|Important|Optional"}],
                            "conflicts": [{"description": "string", "between": ["uri", "uri"], "severity": "Critical|Moderate|Minor"}],
                        },
                    },
                    ensure_ascii=True,
                ),
            },
            ],
            ctx=ctx,
        )

    effects: List[Dict[str, Any]] = []
    supported_hypotheses = 0
    has_blocking_gap = False
    has_active_conflict = False
    best_supported_uri: Optional[str] = None

    for assessment in synthesis.get("hypothesis_assessments") or []:
        confidence = clamp(float(assessment.get("new_confidence") or 0.0))
        if confidence >= 0.7:
            status = HypothesisStatus.SUPPORTED.value
            supported_hypotheses += 1
            if best_supported_uri is None:
                best_supported_uri = str(assessment["uri"])
        elif confidence <= 0.3:
            status = HypothesisStatus.REFUTED.value
        else:
            status = HypothesisStatus.UNCERTAIN.value
        effects.append(
            {
                "action": "transition",
                "concept_ref": str(assessment["uri"]),
                "new_status": status,
                "metadata": {
                    "confidence": confidence,
                    "rationale": str(assessment.get("rationale") or ""),
                },
                "h_contribution": -2.0 if status == HypothesisStatus.SUPPORTED.value else (2.0 if status == HypothesisStatus.UNCERTAIN.value else 1.0),
            }
        )

    for idx, warrant in enumerate(synthesis.get("warrants") or [], start=1):
        rule = str(warrant.get("content") or "")
        if _warrant_exists(rule, ctx):
            continue
        local_id = f"w{idx}"
        effects.append(
            {
                "action": "create",
                "concept_type": "EpistemicWarrant",
                "local_id": local_id,
                "attributes": {
                    "rule": rule,
                    "domain": "deliberative",
                    "strength": clamp(float(warrant.get("strength") or 0.5)),
                    "defeasible": True,
                    "description": rule,
                },
                "h_contribution": -1.0,
            }
        )
        for evidence_uri in warrant.get("connects_evidence") or []:
            effects.append({"action": "link", "source_ref": local_id, "predicate": "fin:connectsEvidence", "target_ref": str(evidence_uri)})
        if warrant.get("connects_hypothesis"):
            effects.append({"action": "link", "source_ref": local_id, "predicate": "fin:connectsHypothesis", "target_ref": str(warrant["connects_hypothesis"])})

    for idx, gap in enumerate(synthesis.get("gaps") or [], start=1):
        description = str(gap.get("description") or "")
        if _gap_exists(description, ctx):
            continue
        criticality = str(gap.get("criticality") or GapCriticality.IMPORTANT.value)
        if criticality == GapCriticality.BLOCKING.value:
            has_blocking_gap = True
        local_id = f"g{idx}"
        effects.append(
            {
                "action": "create",
                "concept_type": "EpistemicGap",
                "local_id": local_id,
                "attributes": {
                    "description": description,
                    "criticality": criticality,
                    "status": GapStatus.OPEN.value,
                },
                "h_contribution": 3.0 if criticality == GapCriticality.BLOCKING.value else 1.0,
            }
        )
        if gap.get("blocks_hypothesis"):
            effects.append({"action": "link", "source_ref": local_id, "predicate": "fin:blocksHypothesis", "target_ref": str(gap["blocks_hypothesis"])})
            effects.append({"action": "link", "source_ref": str(gap["blocks_hypothesis"]), "predicate": "fin:requiresGap", "target_ref": local_id})

    for idx, conflict in enumerate(synthesis.get("conflicts") or [], start=1):
        between_uris = [str(item) for item in conflict.get("between") or [] if item]
        if _conflict_exists(between_uris, ctx):
            has_active_conflict = True
            continue
        has_active_conflict = True
        local_id = f"c{idx}"
        severity = str(conflict.get("severity") or ConflictSeverity.MODERATE.value)
        effects.append(
            {
                "action": "create",
                "concept_type": "EpistemicConflict",
                "local_id": local_id,
                "attributes": {
                    "description": str(conflict.get("description") or ""),
                    "severity": severity,
                    "status": ConflictStatus.ACTIVE.value,
                },
                "h_contribution": 4.0 if severity == ConflictSeverity.CRITICAL.value else 2.0,
            }
        )
        for item_uri in between_uris:
            effects.append({"action": "link", "source_ref": local_id, "predicate": "fin:conflictBetween", "target_ref": str(item_uri)})

    question_status = QuestionStatus.ANSWERED.value if supported_hypotheses > 0 and not has_blocking_gap and not has_active_conflict else QuestionStatus.OPEN.value
    effects.append(
        {
            "action": "transition",
            "concept_ref": question_uri,
            "new_status": question_status,
            "metadata": {},
            "h_contribution": -4.0 if question_status == QuestionStatus.ANSWERED.value else 2.0,
        }
    )
    if question_status == QuestionStatus.ANSWERED.value and best_supported_uri:
        effects.append(
            {
                "action": "link",
                "source_ref": question_uri,
                "predicate": "fin:answeredBy",
                "target_ref": best_supported_uri,
            }
        )
    return json.dumps(
        {
            "epistemic": {"effects": effects},
            "narrative": "Synthesis updated hypotheses, warrants, gaps, and conflicts.",
        },
        ensure_ascii=False,
    )
