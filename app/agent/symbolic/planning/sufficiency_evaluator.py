from __future__ import annotations

from dataclasses import dataclass, field

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.epistemic.registry import ConflictSeverity, ConflictStatus, GapCriticality, GapStatus, QuestionStatus


@dataclass
class SufficiencyState:
    sufficient: bool
    failing_condition: str | None = None
    details: dict[str, bool] = field(default_factory=dict)


class SufficiencyEvaluator:
    def evaluate(self, belief_base: BeliefBase) -> SufficiencyState:
        details = {
            "root_question_present": self._count(
                belief_base,
                'SELECT (COUNT(?q) AS ?count) WHERE { ?q a <http://fin-agent.org/ontology/EpistemicQuestion> . FILTER NOT EXISTS { ?q a <http://fin-agent.org/ontology/EpistemicSubQuestion> } }',
            ) > 0,
            "questions_answered": self._count(
                belief_base,
                f'SELECT (COUNT(?q) AS ?count) WHERE {{ ?q a <http://fin-agent.org/ontology/EpistemicQuestion> ; <http://fin-agent.org/ontology/status> "{QuestionStatus.OPEN.value}" . }}',
            ) == 0,
            "blocking_gaps_resolved": self._count(
                belief_base,
                f'SELECT (COUNT(?g) AS ?count) WHERE {{ ?g a <http://fin-agent.org/ontology/EpistemicGap> ; <http://fin-agent.org/ontology/criticality> "{GapCriticality.BLOCKING.value}" ; <http://fin-agent.org/ontology/status> "{GapStatus.OPEN.value}" . }}',
            ) == 0,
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
