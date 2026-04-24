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
        "trace": {
            "llm_calls": 1,
            "focus_target": {
                "kind": "root_question",
                "content": canonical_question,
                "question_type": question_type,
            },
            "created_items": {
                "questions": [canonical_question] if canonical_question else [],
                "subquestions": [str(item.get("content") or "").strip() for item in frame.get("subquestions") or [] if item.get("content")],
                "hypotheses": [str(item.get("content") or "").strip() for item in frame.get("hypotheses") or [] if item.get("content")],
                "assumptions": [str(item.get("content") or "").strip() for item in frame.get("assumptions") or [] if item.get("content")],
            },
        },
    }


def frame_question(user_input: str, ctx: Optional[ToolContext] = None) -> str:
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
    messages = [
        {"role": "system", "content": "You produce high-quality epistemic frames. Output JSON only."},
        {"role": "user", "content": json.dumps(prompt, ensure_ascii=True)},
    ]
    frame = llm_json(messages, ctx=ctx)
    payload = _effects_from_frame(frame)
    payload["trace"]["llm_prompt"] = messages
    payload["trace"]["llm_response"] = frame
    return json.dumps(payload, ensure_ascii=False)
