from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from app.agent.symbolic.epistemic.registry import AssumptionOrigin, AssumptionStatus, HypothesisStatus, QuestionStatus, QuestionType
from app.tools.neural.context import ToolContext
from app.tools.neural.deliberative.common import clamp, llm_json


FRAME_FEW_SHOTS = [
    {
        "user_input": "What is the capital of Portugal?",
        "good_hypothesis": "Lisbon is the capital of Portugal.",
        "bad_hypothesis": "The answer can be found online.",
    },
    {
        "user_input": "Why did inflation fall in Spain in 2024?",
        "good_hypothesis": "Lower energy prices were a major driver of Spain's inflation decline in 2024.",
        "bad_hypothesis": "There may be several causes.",
    },
    {
        "user_input": "Is product A better than product B for a small team?",
        "good_hypothesis": "Product A offers a better cost-to-collaboration tradeoff than product B for small teams.",
        "bad_hypothesis": "One of them is probably better.",
    },
    {
        "user_input": "Should we migrate this service to Rust?",
        "good_hypothesis": "Migrating the latency-critical service to Rust would reduce p99 latency enough to justify the migration cost.",
        "bad_hypothesis": "Rust has pros and cons.",
    },
]


def _classify_question(user_input: str) -> str:
    lowered = (user_input or "").lower()
    if any(token in lowered for token in ["why", "por que", "cause", "causa"]):
        return QuestionType.CAUSAL.value
    if any(token in lowered for token in ["compare", "compar", "vs", "versus"]):
        return QuestionType.COMPARATIVE.value
    if any(token in lowered for token in ["should", "worth", "best", "better", "deberia", "conviene", "opinion"]):
        return QuestionType.EVALUATIVE.value
    return QuestionType.FACTUAL.value


def _fallback_frame(user_input: str) -> Dict[str, Any]:
    question_type = _classify_question(user_input)
    is_complex = question_type in {QuestionType.COMPARATIVE.value, QuestionType.EVALUATIVE.value}
    subquestion_count = 3 if is_complex else 1
    hypothesis_count = 3 if is_complex else 1
    subquestions = [
        {"content": f"Subquestion {idx}: {user_input}", "priority": float(5 - idx)}
        for idx in range(1, subquestion_count + 1)
    ]
    hypotheses = [
        {
            "content": (
                f"Hypothesis {idx}: the strongest evidence-backed answer to '{user_input}' "
                f"will favor a specific, falsifiable claim."
                if is_complex
                else f"The answer to '{user_input}' is a single verifiable fact."
            ),
            "initial_confidence": clamp(0.45 - ((idx - 1) * 0.05)),
        }
        for idx in range(1, hypothesis_count + 1)
    ]
    if question_type == QuestionType.FACTUAL.value:
        hypotheses[0]["content"] = f"A specific verifiable fact directly answers '{user_input}'."
        subquestions[0]["content"] = f"What directly answers: {user_input}?"
    assumptions = [
        {
            "content": "The answer should be grounded in explicit evidence rather than unsupported intuition.",
            "defeasible": True,
        }
    ]
    return {
        "canonical_question": user_input.strip(),
        "question_type": question_type,
        "subquestions": subquestions,
        "hypotheses": hypotheses,
        "assumptions": assumptions,
    }


def _effects_from_frame(frame: Dict[str, Any]) -> Dict[str, Any]:
    canonical_question = str(frame.get("canonical_question") or "").strip()
    question_type = str(frame.get("question_type") or QuestionType.FACTUAL.value)
    effects: List[Dict[str, Any]] = [
        {
            "action": "create",
            "concept_type": "EpistemicQuestion",
            "local_id": "q_root",
            "attributes": {
                "content": canonical_question,
                "status": QuestionStatus.OPEN.value,
                "questionType": question_type,
            },
            "h_contribution": 5.0,
        }
    ]

    for idx, subquestion in enumerate(frame.get("subquestions") or [], start=1):
        local_id = f"sq{idx}"
        effects.append(
            {
                "action": "create",
                "concept_type": "EpistemicSubQuestion",
                "local_id": local_id,
                "attributes": {
                    "content": str(subquestion.get("content") or "").strip(),
                    "status": QuestionStatus.OPEN.value,
                    "questionType": question_type,
                    "priority": clamp(float(subquestion.get("priority") or (6 - idx)), 1.0, 5.0),
                    "coverageDelta": 0.0,
                },
                "h_contribution": 2.0,
            }
        )
        effects.append(
            {
                "action": "link",
                "source_ref": local_id,
                "predicate": "fin:parentQuestion",
                "target_ref": "q_root",
            }
        )

    for idx, hypothesis in enumerate(frame.get("hypotheses") or [], start=1):
        local_id = f"h{idx}"
        effects.append(
            {
                "action": "create",
                "concept_type": "EpistemicHypothesis",
                "local_id": local_id,
                "attributes": {
                    "content": str(hypothesis.get("content") or "").strip(),
                    "status": HypothesisStatus.OPEN.value,
                    "confidence": clamp(float(hypothesis.get("initial_confidence") or 0.4)),
                    "priority": float(max(1, 4 - idx)),
                    "coverageDelta": 0.0,
                },
                "h_contribution": 1.0,
            }
        )
        effects.append(
            {
                "action": "link",
                "source_ref": "q_root",
                "predicate": "fin:addressedBy",
                "target_ref": local_id,
            }
        )

    for idx, assumption in enumerate(frame.get("assumptions") or [], start=1):
        effects.append(
            {
                "action": "create",
                "concept_type": "EpistemicAssumption",
                "local_id": f"a{idx}",
                "attributes": {
                    "content": str(assumption.get("content") or "").strip(),
                    "origin": AssumptionOrigin.INFERRED.value,
                    "defeasible": bool(assumption.get("defeasible", True)),
                    "status": AssumptionStatus.ACTIVE.value,
                },
            }
        )

    return {
        "epistemic": {"effects": effects},
        "narrative": f"Framed question as {question_type} with {len(frame.get('subquestions') or [])} subquestions.",
    }


def frame_question(user_input: str, ctx: Optional[ToolContext] = None) -> str:
    fallback = _fallback_frame(user_input)
    prompt = {
        "task": "Frame the user question into an epistemic structure. Return JSON only.",
        "requirements": {
            "schema": {
                "canonical_question": "string",
                "question_type": ["Factual", "Causal", "Comparative", "Evaluative"],
                "subquestions": [{"content": "string", "priority": "float 1..5"}],
                "hypotheses": [{"content": "string", "initial_confidence": "float 0..1"}],
                "assumptions": [{"content": "string", "defeasible": "bool"}],
            },
            "rules": [
                "Hypotheses must be falsifiable propositions, not placeholders.",
                "Simple factual questions should yield 1 subquestion and 1 hypothesis.",
                "Evaluative or comparative questions should usually yield 3 subquestions and 3 hypotheses.",
                "Assumptions should be few and only included when useful.",
            ],
            "few_shots": FRAME_FEW_SHOTS,
        },
        "user_input": user_input,
    }
    frame = llm_json(
        [
            {"role": "system", "content": "You produce high-quality epistemic frames. Output JSON only."},
            {"role": "user", "content": json.dumps(prompt, ensure_ascii=True)},
        ],
        ctx=ctx,
        fallback=fallback,
    )
    return json.dumps(_effects_from_frame(frame), ensure_ascii=False)
