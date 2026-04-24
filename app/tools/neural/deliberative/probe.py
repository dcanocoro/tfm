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


def _read_coverage(uri: str, ctx: Optional[ToolContext]) -> float:
    belief_base = ctx.belief_base if ctx else None
    if belief_base is None or not uri:
        return 0.0
    query = f"""
    PREFIX fin: <http://fin-agent.org/ontology/>
    SELECT ?cov WHERE {{
        OPTIONAL {{ <{uri}> fin:coverageDelta ?cov }}
    }}
    LIMIT 1
    """
    raw = belief_base.select_one(query, variable="cov", target="workbench")
    try:
        return clamp(float(raw or 0.0))
    except (TypeError, ValueError):
        return 0.0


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
    duplicate_sources_skipped = 0
    non_actionable_count = 0
    llm_evaluations = 0
    evidence_items: List[Dict[str, Any]] = []
    llm_prompts: List[List[Dict[str, str]]] = []
    llm_responses: List[Dict[str, Any]] = []

    for idx, result in enumerate(search_results, start=1):
        source = str(result.get("url") or "")
        if source and source.startswith("http") and _source_exists(source, ctx):
            duplicate_sources_skipped += 1
            continue
        llm_evaluations += 1
        messages = [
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
        ]
        evaluation = llm_json(messages, ctx=ctx)
        if len(llm_prompts) < 3:
            llm_prompts.append(messages)
            llm_responses.append(evaluation)
        polarities = evaluation.get("polarity_per_hypothesis") or []
        actionable = [item for item in polarities if item.get("polarity") in {"supports", "contradicts"} and item.get("hypothesis_uri")]
        if not actionable:
            non_actionable_count += 1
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
        evidence_items.append(
            {
                "title": str(result.get("title") or "Evidence"),
                "source": str(evaluation.get("source") or source or "internal://source"),
                "polarity": sorted({str(item.get("polarity")) for item in actionable}),
                "content": str(evaluation.get("content") or result.get("content") or target_text)[:160],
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

    if result_count == 0:
        cumulative_coverage = max(cumulative_coverage, _read_coverage(target_uri, ctx))

    if "SubQuestion" in target_type:
        if cumulative_coverage >= 0.7:
            target_status = QuestionStatus.ANSWERED.value
        elif cumulative_coverage > 0.0:
            target_status = QuestionStatus.PARTIALLY_ANSWERED.value
        else:
            target_status = QuestionStatus.OPEN.value
    else:
        target_status = QuestionStatus.OPEN.value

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
                "new_status": None,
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
        "trace": {
            "focus_target": {
                "uri": target_uri,
                "content": target_text,
                "type": target_type,
                "coverage_before": clamp(coverage_current),
                "coverage_after": cumulative_coverage,
            },
            "search_results": len(search_results),
            "llm_calls": llm_evaluations,
            "duplicate_sources_skipped": duplicate_sources_skipped,
            "non_actionable_results": non_actionable_count,
            "result_count": result_count,
            "evidence_items": evidence_items[:3],
            "llm_prompt": llm_prompts,
            "llm_response": llm_responses,
        },
    }
    return json.dumps(payload, ensure_ascii=False)
