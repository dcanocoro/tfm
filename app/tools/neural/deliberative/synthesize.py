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


def _fallback_synthesis(state: Dict[str, Any]) -> Dict[str, Any]:
    assessments: List[Dict[str, Any]] = []
    warrants: List[Dict[str, Any]] = []
    gaps: List[Dict[str, Any]] = []
    conflicts: List[Dict[str, Any]] = []

    for hypothesis in state.get("hypotheses") or []:
        evidence = hypothesis.get("evidence") or []
        supports = [item for item in evidence if item.get("supports")]
        contradicts = [item for item in evidence if item.get("contradicts")]
        if supports and not contradicts:
            new_confidence = clamp(0.7 + (0.1 * min(len(supports), 2)))
            rationale = "Evidence converges in favor of the hypothesis."
            warrants.append(
                {
                    "content": f"The cited evidence consistently supports the claim: {hypothesis.get('content')}",
                    "connects_evidence": [item["e"] for item in supports[:3] if item.get("e")],
                    "connects_hypothesis": hypothesis["uri"],
                    "strength": new_confidence,
                }
            )
        elif contradicts and not supports:
            new_confidence = 0.2
            rationale = "Available evidence weighs against the hypothesis."
        elif supports and contradicts:
            new_confidence = 0.45
            rationale = "Evidence is mixed and unresolved."
            conflicts.append(
                {
                    "description": f"Conflicting evidence remains around hypothesis: {hypothesis.get('content')}",
                    "between": [item["e"] for item in (supports[:1] + contradicts[:1]) if item.get("e")],
                    "severity": "Critical" if len(contradicts) >= len(supports) else "Moderate",
                }
            )
        else:
            new_confidence = hypothesis.get("confidence") or 0.4
            rationale = "No evidence yet; more probing is needed."
            gaps.append(
                {
                    "description": f"Missing evidence to assess hypothesis: {hypothesis.get('content')}",
                    "blocks_hypothesis": hypothesis["uri"],
                    "criticality": GapCriticality.IMPORTANT.value,
                }
            )
        assessments.append(
            {
                "uri": hypothesis["uri"],
                "new_confidence": new_confidence,
                "rationale": rationale,
            }
        )
    return {
        "hypothesis_assessments": assessments,
        "warrants": warrants,
        "gaps": gaps,
        "conflicts": conflicts,
    }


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
        fallback=_fallback_synthesis(state),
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
        local_id = f"w{idx}"
        effects.append(
            {
                "action": "create",
                "concept_type": "EpistemicWarrant",
                "local_id": local_id,
                "attributes": {
                    "rule": str(warrant.get("content") or ""),
                    "domain": "deliberative",
                    "strength": clamp(float(warrant.get("strength") or 0.5)),
                    "defeasible": True,
                    "description": str(warrant.get("content") or ""),
                },
                "h_contribution": -1.0,
            }
        )
        for evidence_uri in warrant.get("connects_evidence") or []:
            effects.append({"action": "link", "source_ref": local_id, "predicate": "fin:connectsEvidence", "target_ref": str(evidence_uri)})
        if warrant.get("connects_hypothesis"):
            effects.append({"action": "link", "source_ref": local_id, "predicate": "fin:connectsHypothesis", "target_ref": str(warrant["connects_hypothesis"])})

    for idx, gap in enumerate(synthesis.get("gaps") or [], start=1):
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
                    "description": str(gap.get("description") or ""),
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
        for item_uri in conflict.get("between") or []:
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
