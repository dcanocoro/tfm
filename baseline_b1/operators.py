from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable

from app.llm_client.llm_client import LLMClient
from app.utils.logging.logger import get_logger

from .metrics import B1MetricsCollector
from .tools import tavily_search

std_logger = logging.getLogger(__name__)
logger = get_logger(__name__)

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


def clamp(value: float, lower: float = 0.0, upper: float = 1.0) -> float:
    return max(lower, min(upper, float(value)))


def _json_dumps(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _message_content(message: Any) -> str:
    content = getattr(message, "content", None)
    if content is None and isinstance(message, dict):
        content = message.get("content")
    return str(content or "")


def _preview(value: Any, max_chars: int = 500) -> str:
    text = str(value or "")
    return text if len(text) <= max_chars else text[: max_chars - 3] + "..."


class B1Operators:
    def __init__(
        self,
        *,
        llm: LLMClient,
        collector: B1MetricsCollector,
        search_fn: Callable[..., list[dict[str, Any]]] = tavily_search,
    ) -> None:
        self.llm = llm
        self.collector = collector
        self.search_fn = search_fn

    def _llm_json(self, messages: list[dict[str, str]], *, operator: str) -> dict[str, Any]:
        logger.info(
            "b1_operator_llm_start",
            operator=operator,
            message_count=len(messages),
            prompt_preview=_preview(messages[-1].get("content") if messages else ""),
        )
        response = self.llm.chat(messages, response_format={"type": "json_object"})
        self.collector.record_llm_call(
            operator=operator,
            usage=response.get("usage"),
            latency=response.get("latency"),
            internal=True,
        )
        content = _message_content(response.get("message"))
        logger.info(
            "b1_operator_llm_response",
            operator=operator,
            usage=response.get("usage"),
            latency=response.get("latency"),
            content_preview=_preview(content),
        )
        if not content:
            logger.error("b1_operator_llm_empty_content", operator=operator)
            raise ValueError(f"{operator} LLM returned empty JSON content.")
        try:
            value = json.loads(content)
        except json.JSONDecodeError as exc:
            logger.error(
                "b1_operator_llm_invalid_json",
                operator=operator,
                content_preview=_preview(content),
            )
            raise ValueError(f"{operator} LLM returned invalid JSON content.") from exc
        if not isinstance(value, dict):
            logger.error("b1_operator_llm_non_object_json", operator=operator, value_type=type(value).__name__)
            raise ValueError(f"{operator} LLM response must be a JSON object.")
        return value

    def frame_question(self, user_input: str) -> str:
        logger.info("b1_operator_start", operator="frame_question", user_input_preview=_preview(user_input))
        prompt = {
            "task": "Frame the user question into an epistemic structure. Return JSON only.",
            "requirements": {
                "schema": {
                    "canonical_question": "string",
                    "question_type": ["Factual", "Causal", "Comparative", "Evaluative"],
                    "subquestions": [{"content": "string", "priority": "float 1..5"}],
                    "hypotheses": [{"id": "string", "content": "string", "initial_confidence": "float 0..1"}],
                    "assumptions": [{"content": "string", "defeasible": "bool"}],
                },
                "rules": [
                    "Hypotheses must be falsifiable propositions, not placeholders.",
                    "Simple factual questions should yield 1 subquestion and 1 hypothesis.",
                    "Evaluative or comparative questions should usually yield 3 subquestions and 3 hypotheses.",
                    "Assumptions should be few and only included when useful.",
                    "Use stable local ids h1, h2, h3 for hypotheses when possible.",
                ],
                "few_shots": FRAME_FEW_SHOTS,
            },
            "user_input": user_input,
        }
        messages = [
            {"role": "system", "content": "You produce high-quality epistemic frames. Output JSON only."},
            {"role": "user", "content": json.dumps(prompt, ensure_ascii=True)},
        ]
        frame = self._llm_json(messages, operator="frame_question")
        for idx, hypothesis in enumerate(frame.get("hypotheses") or [], start=1):
            if isinstance(hypothesis, dict) and not hypothesis.get("id"):
                hypothesis["id"] = f"h{idx}"
        payload = {
            "narrative": f"Framed question as {frame.get('question_type') or 'Factual'} with {len(frame.get('subquestions') or [])} subquestions.",
            "structured_output": frame,
            "trace": {
                "llm_calls": 1,
                "created_items": {
                    "questions": [frame.get("canonical_question")] if frame.get("canonical_question") else [],
                    "subquestions": [item.get("content") for item in frame.get("subquestions") or [] if isinstance(item, dict)],
                    "hypotheses": [item.get("content") for item in frame.get("hypotheses") or [] if isinstance(item, dict)],
                    "assumptions": [item.get("content") for item in frame.get("assumptions") or [] if isinstance(item, dict)],
                },
            },
        }
        logger.info(
            "b1_operator_success",
            operator="frame_question",
            subquestions=len(frame.get("subquestions") or []),
            hypotheses=len(frame.get("hypotheses") or []),
            assumptions=len(frame.get("assumptions") or []),
        )
        return _json_dumps(payload)

    def probe_target(
        self,
        target_text: str,
        target_type: str,
        competing_hypotheses: list[dict[str, Any]] | None = None,
    ) -> str:
        hypotheses = competing_hypotheses or []
        logger.info(
            "b1_operator_start",
            operator="probe_target",
            target_type=target_type,
            target_preview=_preview(target_text),
            competing_hypotheses=len(hypotheses),
        )
        started = time.perf_counter()
        search_results = self.search_fn(target_text.strip(), max_results=3)
        self.collector.record_tavily_call(time.perf_counter() - started)
        logger.info(
            "b1_probe_search_results",
            target_preview=_preview(target_text),
            search_results=len(search_results),
            latency=time.perf_counter() - started,
        )
        evidence_items: list[dict[str, Any]] = []
        coverage_after = 0.0
        non_actionable_count = 0

        for idx, result in enumerate(search_results, start=1):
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
            evaluation = self._llm_json(messages, operator="probe_target")
            polarities = evaluation.get("polarity_per_hypothesis") or []
            actionable = [
                item
                for item in polarities
                if isinstance(item, dict)
                and item.get("polarity") in {"supports", "contradicts"}
                and item.get("hypothesis_uri")
            ]
            if not actionable:
                non_actionable_count += 1
                continue
            coverage_delta = clamp(float(evaluation.get("coverage_delta") or 0.0))
            coverage_after = clamp(coverage_after + coverage_delta)
            evidence_items.append(
                {
                    "id": f"e{idx}",
                    "content": str(evaluation.get("content") or result.get("content") or target_text),
                    "source": str(evaluation.get("source") or result.get("url") or "internal://source"),
                    "title": str(result.get("title") or "Evidence"),
                    "relevance": clamp(float(evaluation.get("relevance") or 0.0)),
                    "coverage_delta": coverage_delta,
                    "polarity_per_hypothesis": actionable,
                }
            )

        structured_output = {
            "evidence_items": evidence_items,
            "coverage_after": coverage_after,
            "search_results_count": len(search_results),
        }
        payload = {
            "narrative": f"Probe gathered {len(evidence_items)} assessed evidence items for target text.",
            "structured_output": structured_output,
            "trace": {
                "llm_calls": len(search_results),
                "search_results": len(search_results),
                "non_actionable_results": non_actionable_count,
                "result_count": len(evidence_items),
            },
        }
        logger.info(
            "b1_operator_success",
            operator="probe_target",
            evidence_items=len(evidence_items),
            coverage_after=coverage_after,
            non_actionable_results=non_actionable_count,
        )
        return _json_dumps(payload)

    def synthesize_state(
        self,
        question_text: str,
        hypotheses_with_evidence: list[dict[str, Any]] | None = None,
    ) -> str:
        state = {"question_text": question_text, "hypotheses": hypotheses_with_evidence or []}
        logger.info(
            "b1_operator_start",
            operator="synthesize_state",
            question_preview=_preview(question_text),
            hypotheses=len(state["hypotheses"]),
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "Synthesize the epistemic state. Emit domain-specific warrants, honest gaps, and real conflicts. "
                    "Return JSON only.\n\n"
                    "CONFIDENCE RULES (strict):\n"
                    "1. Each hypothesis has a 'confidence' field reflecting its current value in the provided state.\n"
                    "2. You MUST NOT lower a hypothesis's confidence unless NEW contradictory evidence is present in the provided state.\n"
                    "3. If you have no new evidence about a hypothesis, omit it from 'hypothesis_assessments' or restate its current confidence.\n"
                    "4. New supporting evidence may raise confidence; absence of contradiction does NOT justify lowering it.\n"
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "question_text": question_text,
                        "state": state,
                        "schema": {
                            "hypothesis_assessments": [{"id": "string", "new_confidence": "float", "status": "Supported|Uncertain|Refuted", "rationale": "string"}],
                            "warrants": [{"content": "string", "connects_evidence": ["id"], "connects_hypothesis": "id", "strength": "float"}],
                            "gaps": [{"description": "string", "blocks_hypothesis": "id", "criticality": "Blocking|Important|Optional"}],
                            "conflicts": [{"description": "string", "between": ["id", "id"], "severity": "Critical|Moderate|Minor"}],
                            "question_status": "Answered|Open",
                        },
                    },
                    ensure_ascii=True,
                ),
            },
        ]
        synthesis = self._llm_json(messages, operator="synthesize_state")
        payload = {
            "narrative": "Synthesis updated hypothesis assessments, warrants, gaps, and conflicts.",
            "structured_output": synthesis,
            "trace": {
                "llm_calls": 1,
                "hypothesis_assessments": synthesis.get("hypothesis_assessments") or [],
                "warrants": [item.get("content") for item in synthesis.get("warrants") or [] if isinstance(item, dict)][:3],
                "gaps": [item.get("description") for item in synthesis.get("gaps") or [] if isinstance(item, dict)][:3],
                "conflicts": [item.get("description") for item in synthesis.get("conflicts") or [] if isinstance(item, dict)][:3],
                "question_status": synthesis.get("question_status"),
            },
        }
        logger.info(
            "b1_operator_success",
            operator="synthesize_state",
            assessments=len(synthesis.get("hypothesis_assessments") or []),
            warrants=len(synthesis.get("warrants") or []),
            gaps=len(synthesis.get("gaps") or []),
            conflicts=len(synthesis.get("conflicts") or []),
            question_status=synthesis.get("question_status"),
        )
        return _json_dumps(payload)

    def reconsider_state(
        self,
        conflicts: list[dict[str, Any]] | None = None,
        hypotheses: list[dict[str, Any]] | None = None,
    ) -> str:
        state = {"conflicts": conflicts or [], "hypotheses": hypotheses or []}
        logger.info(
            "b1_operator_start",
            operator="reconsider_state",
            conflicts=len(state["conflicts"]),
            hypotheses=len(state["hypotheses"]),
        )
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
                        "state": state,
                        "fallback_policy": {
                            "clear_asymmetry_threshold": "contradictions >= supports + 2 and competing hypothesis net support at least 2 points higher",
                        },
                        "schema": {
                            "retractions": [{"id": "string", "reason": "string", "cascade": "bool"}],
                            "new_status_by_id": {"id": "Refuted|Retracted|Challenged"},
                            "conflict_resolutions": [{"conflict_id": "string", "resolution": "string"}],
                        },
                    },
                    ensure_ascii=True,
                ),
            },
        ]
        reconsideration = self._llm_json(messages, operator="reconsider_state")
        payload = {
            "narrative": "Reconsideration retracted unstable claims and resolved addressed conflicts.",
            "structured_output": reconsideration,
            "trace": {
                "llm_calls": 1,
                "retractions": reconsideration.get("retractions") or [],
                "resolved_conflicts": reconsideration.get("conflict_resolutions") or [],
            },
        }
        logger.info(
            "b1_operator_success",
            operator="reconsider_state",
            retractions=len(reconsideration.get("retractions") or []),
            resolutions=len(reconsideration.get("conflict_resolutions") or []),
        )
        return _json_dumps(payload)

    def commit_answer(
        self,
        question_text: str,
        hypotheses: list[dict[str, Any]] | None = None,
        warrants: list[dict[str, Any]] | None = None,
        conflicts: list[dict[str, Any]] | None = None,
        gaps: list[dict[str, Any]] | None = None,
        assumptions: list[dict[str, Any]] | None = None,
    ) -> str:
        state = {
            "question": {"content": question_text},
            "hypotheses": hypotheses or [],
            "warrants": warrants or [],
            "conflicts": conflicts or [],
            "gaps": gaps or [],
            "assumptions": assumptions or [],
        }
        logger.info(
            "b1_operator_start",
            operator="commit_answer",
            question_preview=_preview(question_text),
            hypotheses=len(state["hypotheses"]),
            warrants=len(state["warrants"]),
            conflicts=len(state["conflicts"]),
            gaps=len(state["gaps"]),
            assumptions=len(state["assumptions"]),
        )
        content = ""
        retry_reason: str | None = None
        last_error: Exception | None = None
        raw_answer: dict[str, Any] = {}
        for attempt in range(2):
            try:
                messages = _build_commit_messages(state, retry_reason=retry_reason)
                answer = self._llm_json(messages, operator="commit_answer")
                raw_answer = answer
                content = str(answer.get("content") or "").strip()
                if _is_commit_content_valid(content):
                    break
                retry_reason = "content was empty or too short"
                logger.warning(
                    "b1_commit_answer_invalid_content",
                    attempt=attempt + 1,
                    word_count=len(content.split()) if content else 0,
                )
                std_logger.warning("B1 CommitAnswer returned invalid content on attempt %d", attempt + 1)
            except Exception as exc:
                last_error = exc
                retry_reason = str(exc)
                logger.warning(
                    "b1_commit_answer_generation_failed",
                    attempt=attempt + 1,
                    error=str(exc),
                )
                std_logger.warning("B1 CommitAnswer generation failed on attempt %d: %s", attempt + 1, exc)
        if not _is_commit_content_valid(content):
            if last_error is not None:
                raise ValueError(f"CommitAnswer failed after LLM retries: {last_error}") from last_error
            raise ValueError("CommitAnswer requires non-empty long-form content from the LLM.")
        payload = {
            "narrative": content,
            "structured_output": {"content": content},
            "trace": {
                "llm_calls": 2 if retry_reason else 1,
                "answer_preview": content[:240],
                "answer_full": content,
                "question": question_text,
                "llm_response": raw_answer,
            },
        }
        logger.info(
            "b1_operator_success",
            operator="commit_answer",
            word_count=len(content.split()),
            retried=bool(retry_reason),
        )
        return _json_dumps(payload)


def _build_commit_messages(state: dict[str, Any], retry_reason: str | None = None) -> list[dict[str, str]]:
    system_content = (
        "Write the final answer from the epistemic state. "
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
        {"role": "system", "content": system_content},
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
