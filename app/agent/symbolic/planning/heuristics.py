from __future__ import annotations

from dataclasses import dataclass

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.epistemic.registry import ConflictStatus, ConflictSeverity, GapCriticality, GapStatus, HypothesisStatus, QuestionStatus
from app.agent.symbolic.knowledge_model import OperatorSpec


@dataclass
class HeuristicTerms:
    questions_open: int = 0
    gaps_blocking_open: int = 0
    hypotheses_open_addressed: int = 0
    conflicts_active: int = 0
    warrants_challenged_unresolved: int = 0
    assumptions_challenged: int = 0
    invariant_violations: int = 0
    hypotheses_supported: int = 0
    questions_answered: int = 0


@dataclass
class HeuristicEvaluation:
    value: float
    terms: HeuristicTerms


class HeuristicFunction:
    WEIGHTS = dict(w1=5, w2=8, w3=4, w4=7, w5=7, w6=4, w7=9, w8=3, w9=6)

    def evaluate(self, belief_base: BeliefBase) -> HeuristicEvaluation:
        terms = HeuristicTerms(
            questions_open=self._count(
                belief_base,
                f"""
                SELECT (COUNT(?q) AS ?count) WHERE {{
                    ?q a <http://fin-agent.org/ontology/EpistemicQuestion> ;
                       <http://fin-agent.org/ontology/status> "{QuestionStatus.OPEN.value}" .
                    FILTER NOT EXISTS {{ ?q a <http://fin-agent.org/ontology/EpistemicSubQuestion> }}
                }}
                """,
            ),
            gaps_blocking_open=self._count(
                belief_base,
                f'SELECT (COUNT(?g) AS ?count) WHERE {{ ?g a <http://fin-agent.org/ontology/EpistemicGap> ; <http://fin-agent.org/ontology/criticality> "{GapCriticality.BLOCKING.value}" ; <http://fin-agent.org/ontology/status> "{GapStatus.OPEN.value}" . }}',
            ),
            hypotheses_open_addressed=self._count(
                belief_base,
                f'SELECT (COUNT(DISTINCT ?h) AS ?count) WHERE {{ ?q a <http://fin-agent.org/ontology/EpistemicQuestion> ; <http://fin-agent.org/ontology/addressedBy> ?h . ?h a <http://fin-agent.org/ontology/EpistemicHypothesis> ; <http://fin-agent.org/ontology/status> "{HypothesisStatus.OPEN.value}" . }}',
            ),
            conflicts_active=self._count(
                belief_base,
                f'SELECT (COUNT(?c) AS ?count) WHERE {{ ?c a <http://fin-agent.org/ontology/EpistemicConflict> ; <http://fin-agent.org/ontology/status> "{ConflictStatus.ACTIVE.value}" . }}',
            ),
            warrants_challenged_unresolved=self._count(
                belief_base,
                f'SELECT (COUNT(DISTINCT ?w) AS ?count) WHERE {{ ?w a <http://fin-agent.org/ontology/EpistemicWarrant> ; <http://fin-agent.org/ontology/challengedByConflict> ?c . ?c <http://fin-agent.org/ontology/status> "{ConflictStatus.ACTIVE.value}" . }}',
            ),
            assumptions_challenged=self._count(
                belief_base,
                'SELECT (COUNT(?a) AS ?count) WHERE { ?a a <http://fin-agent.org/ontology/EpistemicAssumption> ; <http://fin-agent.org/ontology/status> "Challenged" . }',
            ),
            invariant_violations=self._count(
                belief_base,
                'SELECT (COUNT(?v) AS ?count) WHERE { ?v a <http://fin-agent.org/memory/InvariantViolation> . }',
            ),
            hypotheses_supported=self._count(
                belief_base,
                f'SELECT (COUNT(?h) AS ?count) WHERE {{ ?h a <http://fin-agent.org/ontology/EpistemicHypothesis> ; <http://fin-agent.org/ontology/status> "{HypothesisStatus.SUPPORTED.value}" . }}',
            ),
            questions_answered=self._count(
                belief_base,
                f"""
                SELECT (COUNT(?q) AS ?count) WHERE {{
                    ?q a <http://fin-agent.org/ontology/EpistemicQuestion> ;
                       <http://fin-agent.org/ontology/status> "{QuestionStatus.ANSWERED.value}" .
                    FILTER NOT EXISTS {{ ?q a <http://fin-agent.org/ontology/EpistemicSubQuestion> }}
                }}
                """,
            ),
        )
        value = (
            self.WEIGHTS["w1"] * terms.questions_open
            + self.WEIGHTS["w2"] * terms.gaps_blocking_open
            + self.WEIGHTS["w3"] * terms.hypotheses_open_addressed
            + self.WEIGHTS["w4"] * terms.conflicts_active
            + self.WEIGHTS["w5"] * terms.warrants_challenged_unresolved
            + self.WEIGHTS["w6"] * terms.assumptions_challenged
            + self.WEIGHTS["w7"] * terms.invariant_violations
            - self.WEIGHTS["w8"] * terms.hypotheses_supported
            - self.WEIGHTS["w9"] * terms.questions_answered
        )
        return HeuristicEvaluation(value=float(value), terms=terms)

    def estimate_delta(self, operator_spec: OperatorSpec) -> float:
        if operator_spec.expected_h_delta is not None:
            return float(operator_spec.expected_h_delta)
        return float(sum(effect.h_contribution for effect in operator_spec.epistemic_effects))

    def _count(self, belief_base: BeliefBase, query: str) -> int:
        return belief_base.count(query, target="workbench")
