from __future__ import annotations

from dataclasses import dataclass, field

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.epistemic.registry import ConflictSeverity, ConflictStatus, GapCriticality, GapStatus, HypothesisStatus, QuestionStatus


@dataclass
class SufficiencyState:
    sufficient: bool
    failing_condition: str | None = None
    details: dict[str, bool] = field(default_factory=dict)


class SufficiencyEvaluator:
    def evaluate(self, belief_base: BeliefBase) -> SufficiencyState:
        answer_available = belief_base.ask(
            f"""
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {{
              ?h a fin:EpistemicHypothesis ;
                 fin:status "{HypothesisStatus.SUPPORTED.value}" .
              FILTER NOT EXISTS {{
                ?g a fin:EpistemicGap ;
                   fin:criticality "{GapCriticality.BLOCKING.value}" ;
                   fin:status "{GapStatus.OPEN.value}" ;
                   fin:blocksHypothesis ?h .
              }}
            }}
            """,
            target="workbench",
        )
        root_question_answered = belief_base.ask(
            f"""
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {{
              ?q a fin:EpistemicQuestion ;
                 fin:status "{QuestionStatus.ANSWERED.value}" .
              FILTER NOT EXISTS {{ ?q a fin:EpistemicSubQuestion }}
            }}
            """,
            target="workbench",
        )
        factual_answer_ready = belief_base.ask(
            f"""
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {{
              ?q a fin:EpistemicQuestion ;
                 fin:questionType "Factual" .
              FILTER NOT EXISTS {{ ?q a fin:EpistemicSubQuestion }}
              ?h a fin:EpistemicHypothesis ;
                 fin:status "{HypothesisStatus.SUPPORTED.value}" .
              FILTER NOT EXISTS {{
                ?g a fin:EpistemicGap ;
                   fin:criticality "{GapCriticality.BLOCKING.value}" ;
                   fin:status "{GapStatus.OPEN.value}" ;
                   fin:blocksHypothesis ?h .
              }}
            }}
            """,
            target="workbench",
        )

        details = {
            "root_question_present": self._count(
                belief_base,
                'SELECT (COUNT(?q) AS ?count) WHERE { ?q a <http://fin-agent.org/ontology/EpistemicQuestion> . FILTER NOT EXISTS { ?q a <http://fin-agent.org/ontology/EpistemicSubQuestion> } }',
            ) > 0,
            "answer_available": answer_available,
            "response_ready": root_question_answered or factual_answer_ready,
            "critical_conflicts_resolved": self._count(
                belief_base,
                f'SELECT (COUNT(?c) AS ?count) WHERE {{ ?c a <http://fin-agent.org/ontology/EpistemicConflict> ; <http://fin-agent.org/ontology/severity> "{ConflictSeverity.CRITICAL.value}" ; <http://fin-agent.org/ontology/status> "{ConflictStatus.ACTIVE.value}" . }}',
            ) == 0,
            "challenged_warrants_resolved": self._count(
                belief_base,
                f'SELECT (COUNT(DISTINCT ?w) AS ?count) WHERE {{ ?w a <http://fin-agent.org/ontology/EpistemicWarrant> ; <http://fin-agent.org/ontology/challengedByConflict> ?c . ?c <http://fin-agent.org/ontology/status> "{ConflictStatus.ACTIVE.value}" . }}',
            ) == 0,
            "invariants_hold": self._count(
                belief_base,
                'SELECT (COUNT(?v) AS ?count) WHERE { ?v a <http://fin-agent.org/memory/InvariantViolation> . }',
            ) == 0,
        }
        failing = next((name for name, ok in details.items() if not ok), None)
        return SufficiencyState(sufficient=failing is None, failing_condition=failing, details=details)

    def is_sufficient(self, belief_base: BeliefBase) -> bool:
        return self.evaluate(belief_base).sufficient

    def _count(self, belief_base: BeliefBase, query: str) -> int:
        return belief_base.count(query, target="workbench")
