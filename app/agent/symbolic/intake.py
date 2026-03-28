from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.epistemic.payload import OperatorOutput
from app.agent.symbolic.epistemic.registry import AssumptionOrigin, AssumptionStatus, HypothesisStatus, QuestionStatus, QuestionType
from app.agent.symbolic.workbench.api import WorkbenchAPI


@dataclass
class IntakeResult:
    question_uri: str
    hypothesis_uris: list[str] = field(default_factory=list)
    assumption_uris: list[str] = field(default_factory=list)
    narrative_fragment: str | None = None


class IntakeProcessor:
    def __init__(self, llm_client: Any, workbench_api: WorkbenchAPI) -> None:
        self.llm_client = llm_client
        self.workbench_api = workbench_api

    async def process(
        self,
        user_input: str,
        belief_base: BeliefBase,
        recorder=None,
    ) -> IntakeResult:
        payload = self._fallback_payload(user_input)
        if self.llm_client is not None:
            try:
                response = await self.llm_client.achat(
                    self._messages(user_input),
                    response_format={"type": "json_object"},
                )
                payload = OperatorOutput.model_validate_json(response["message"].content)
            except Exception:
                payload = self._fallback_payload(user_input)

        created: dict[str, str] = {}
        for effect in payload.epistemic.effects:
            if effect.action == "create":
                uri = self.workbench_api.create_concept(effect.concept_type, effect.local_id, effect.attributes)
                created[effect.local_id] = uri
            elif effect.action == "link":
                self.workbench_api.link_concepts(
                    self.workbench_api.resolve_local_ref(effect.source_ref, created),
                    effect.predicate,
                    self.workbench_api.resolve_local_ref(effect.target_ref, created),
                )
            elif effect.action == "transition":
                self.workbench_api.transition_concept(
                    self.workbench_api.resolve_local_ref(effect.concept_ref, created),
                    effect.new_status,
                    effect.metadata,
                )

        question_uri = created.get("q1", "")
        hypothesis_uris = [uri for key, uri in created.items() if key.startswith("h")]
        assumption_uris = [uri for key, uri in created.items() if key.startswith("a")]
        self.workbench_api.replace_active_goals([("ResolveQuestion", 1.0, {"question_uri": question_uri})])
        return IntakeResult(
            question_uri=question_uri,
            hypothesis_uris=hypothesis_uris,
            assumption_uris=assumption_uris,
            narrative_fragment=payload.narrative,
        )

    def _messages(self, user_input: str) -> list[dict[str, str]]:
        prompt = {
            "instruction": "Return an OperatorOutput-compatible JSON payload for intake.",
            "user_input": user_input,
            "requirements": {
                "create": ["one EpistemicQuestion", "optional initial EpistemicHypothesis", "optional EpistemicAssumption"],
                "statuses": {
                    "question": [status.value for status in QuestionStatus],
                    "hypothesis": [status.value for status in HypothesisStatus],
                    "assumption": [status.value for status in AssumptionStatus],
                },
            },
        }
        return [
            {"role": "system", "content": "You ground user input into epistemic concepts. Output JSON only."},
            {"role": "user", "content": json.dumps(prompt, ensure_ascii=True)},
        ]

    def _fallback_payload(self, user_input: str) -> OperatorOutput:
        question_type = self._classify_question(user_input)
        return OperatorOutput.model_validate(
            {
                "epistemic": {
                    "effects": [
                        {
                            "action": "create",
                            "concept_type": "EpistemicQuestion",
                            "local_id": "q1",
                            "attributes": {
                                "content": user_input,
                                "status": QuestionStatus.OPEN.value,
                                "questionType": question_type.value,
                            },
                        },
                        {
                            "action": "create",
                            "concept_type": "EpistemicAssumption",
                            "local_id": "a1",
                            "attributes": {
                                "content": "The answer should be grounded in explicit evidence.",
                                "origin": AssumptionOrigin.INFERRED.value,
                                "defeasible": True,
                                "status": AssumptionStatus.ACTIVE.value,
                            },
                        },
                    ]
                },
                "narrative": f"Pregunta enmarcada como {question_type.value}.",
            }
        )

    def _classify_question(self, user_input: str) -> QuestionType:
        lowered = (user_input or "").lower()
        if any(token in lowered for token in ["why", "por que", "causa"]):
            return QuestionType.CAUSAL
        if any(token in lowered for token in ["compare", "compar", "vs", "versus"]):
            return QuestionType.COMPARATIVE
        if any(token in lowered for token in ["should", "deberia", "worth", "conviene", "opinion"]):
            return QuestionType.EVALUATIVE
        return QuestionType.FACTUAL
