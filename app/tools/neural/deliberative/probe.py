from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from app.agent.symbolic.epistemic.registry import EvidenceModality, EvidenceStatus, QuestionStatus
from app.tools.neural.context import ToolContext
from app.tools.neural.deliberative.common import clamp, llm_json, parse_json_list, web_search


def _load_hypotheses(ctx: Optional[ToolContext]) -> List[Dict[str, Any]]:
    belief_base = ctx.belief_base if ctx else None
    if belief_base is None:
        return []
    query = """
    PREFIX fin: <http://fin-agent.org/ontology/>
    SELECT ?uri ?content ?confidence WHERE {
        ?uri a fin:EpistemicHypothesis ;
             fin:content ?content ;
             fin:status ?status .
        OPTIONAL { ?uri fin:confidence ?confidence }
        FILTER(STR(?status) IN ("Open", "Supported", "Uncertain"))
    }
    ORDER BY DESC(?confidence) ?uri
    """
    return [dict(row) for row in belief_base.select(query, target="workbench")]


def _source_exists(source_url: str, ctx: Optional[ToolContext]) -> bool:
    belief_base = ctx.belief_base if ctx else None
    if belief_base is None or not source_url:
        return False
    query = f"""
    PREFIX fin: <http://fin-agent.org/ontology/>
    ASK {{ ?e a fin:EpistemicEvidence ; fin:sourceUrl <{source_url}> . }}
    """
    return bool(belief_base.ask(query, target="workbench"))


def _fallback_eval(result: Dict[str, Any], hypotheses: List[Dict[str, Any]]) -> Dict[str, Any]:
    first_hypothesis = hypotheses[0] if hypotheses else {"uri": "", "content": ""}
    text = f"{result.get('title') or ''}. {result.get('content') or ''}".strip()
    lowered = text.lower()
    polarity = "supports"
    if any(token in lowered for token in [" not ", " false", " deny", " contradict", " risk", " downside"]):
        polarity = "contradicts"
    evaluation = {
        "content": text or "Relevant evidence",
        "source": result.get("url") or "internal://source",
        "relevance": clamp(result.get("score") or 0.5),
        "coverage_delta": 0.75 if (result.get("score") or 0.0) > 0.6 else 0.45,
        "polarity_per_hypothesis": [],
    }
    if first_hypothesis.get("uri"):
        evaluation["polarity_per_hypothesis"].append(
            {
                "hypothesis_uri": first_hypothesis["uri"],
                "polarity": polarity,
                "strength": clamp(0.7 if polarity == "supports" else 0.6),
            }
        )
    return evaluation


def probe_target(
    target_uri: str,
    target_text: str,
    target_type: str,
    coverage_current: float = 0.0,
    competing_hypotheses_json: Optional[str] = None,
    ctx: Optional[ToolContext] = None,
) -> str:
    hypotheses = parse_json_list(competing_hypotheses_json) or _load_hypotheses(ctx)
    query = target_text.strip()
    search_results = web_search(query, max_results=3)
    effects: List[Dict[str, Any]] = []
    cumulative_coverage = clamp(coverage_current)
    result_count = 0
    hypothesis_coverage: Dict[str, float] = {}

    for idx, result in enumerate(search_results, start=1):
        source = str(result.get("url") or "")
        if source and source.startswith("http") and _source_exists(source, ctx):
            continue
        fallback = _fallback_eval(result, hypotheses)
        evaluation = llm_json(
            [
                {
                    "role": "system",
                    "content": (
                        "Evaluate one evidence item against the target and competing hypotheses. "
                        "Return JSON only."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "target_text": target_text,
                            "target_type": target_type,
                            "result": result,
                            "competing_hypotheses": hypotheses,
                            "schema": {
                                "content": "string",
                                "source": "url",
                                "relevance": "float 0..1",
                                "coverage_delta": "float 0..1",
                                "polarity_per_hypothesis": [
                                    {
                                        "hypothesis_uri": "string",
                                        "polarity": "supports|contradicts|orthogonal",
                                        "strength": "float 0..1",
                                    }
                                ],
                            },
                        },
                        ensure_ascii=True,
                    ),
                },
            ],
            ctx=ctx,
            fallback=fallback,
        )
        polarities = evaluation.get("polarity_per_hypothesis") or []
        actionable = [item for item in polarities if item.get("polarity") in {"supports", "contradicts"} and item.get("hypothesis_uri")]
        if not actionable:
            continue

        local_id = f"e{idx}"
        relevance = clamp(float(evaluation.get("relevance") or 0.0))
        coverage_delta = clamp(float(evaluation.get("coverage_delta") or 0.0))
        evidence_strength = clamp(max(item.get("strength") or 0.0 for item in actionable))
        effects.append(
            {
                "action": "create",
                "concept_type": "EpistemicEvidence",
                "local_id": local_id,
                "attributes": {
                    "content": str(evaluation.get("content") or result.get("content") or target_text),
                    "source": str(evaluation.get("source") or source or "internal://source"),
                    "relevance": relevance,
                    "coverageDelta": coverage_delta,
                    "strength": evidence_strength,
                    "modality": EvidenceModality.DOCUMENT.value,
                    "status": EvidenceStatus.ASSESSED.value,
                    "description": str(result.get("title") or "Evidence"),
                },
                "h_contribution": -1.0 * coverage_delta if relevance > 0.2 else 0.0,
            }
        )
        for link_idx, polarity in enumerate(actionable, start=1):
            hypothesis_uri = str(polarity["hypothesis_uri"])
            predicate = "fin:supportsHypothesis" if polarity.get("polarity") == "supports" else "fin:contradictsHypothesis"
            inverse_predicate = "fin:supportedBy" if polarity.get("polarity") == "supports" else "fin:contradictedBy"
            effects.append(
                {
                    "action": "link",
                    "source_ref": local_id,
                    "predicate": predicate,
                    "target_ref": hypothesis_uri,
                }
            )
            effects.append(
                {
                    "action": "link",
                    "source_ref": hypothesis_uri,
                    "predicate": inverse_predicate,
                    "target_ref": local_id,
                }
            )
            hypothesis_coverage[hypothesis_uri] = clamp(hypothesis_coverage.get(hypothesis_uri, 0.0) + coverage_delta)
        cumulative_coverage = clamp(cumulative_coverage + coverage_delta)
        result_count += 1

    target_status = QuestionStatus.ANSWERED.value if cumulative_coverage >= 0.7 and "SubQuestion" in target_type else QuestionStatus.PARTIALLY_ANSWERED.value
    transition_metadata: Dict[str, Any] = {"coverageDelta": cumulative_coverage}
    if "SubQuestion" in target_type:
        transition_metadata["confidence"] = cumulative_coverage
    effects.append(
        {
            "action": "transition",
            "concept_ref": target_uri,
            "new_status": target_status if "SubQuestion" in target_type else "Open",
            "metadata": transition_metadata,
            "h_contribution": -1.0 if cumulative_coverage >= 0.7 else 0.0,
        }
    )
    for hypothesis_uri, hypothesis_delta in hypothesis_coverage.items():
        effects.append(
            {
                "action": "transition",
                "concept_ref": hypothesis_uri,
                "new_status": "Open",
                "metadata": {"coverageDelta": clamp(hypothesis_delta)},
                "h_contribution": -0.5 if hypothesis_delta >= 0.7 else 0.0,
            }
        )
    if "SubQuestion" in target_type and hypothesis_coverage:
        best_hypothesis_uri = max(hypothesis_coverage.items(), key=lambda item: item[1])[0]
        effects.append(
            {
                "action": "link",
                "source_ref": target_uri,
                "predicate": "fin:answeredBy",
                "target_ref": best_hypothesis_uri,
            }
        )
    payload = {
        "epistemic": {"effects": effects},
        "narrative": f"Probe gathered {result_count} assessed evidence items for target {target_uri}.",
    }
    return json.dumps(payload, ensure_ascii=False)
