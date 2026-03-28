from __future__ import annotations

from dataclasses import dataclass

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.epistemic.registry import AssumptionStatus, ConflictSeverity, ConflictStatus, EvidenceModality
from app.agent.symbolic.workbench.api import WorkbenchAPI


@dataclass
class InvariantViolation:
    concept_uri: str
    concept_type: str
    rule: str
    detail: str


class InvariantChecker:
    def __init__(self, workbench_api: WorkbenchAPI) -> None:
        self.workbench_api = workbench_api

    def check_all(self, belief_base: BeliefBase) -> list[InvariantViolation]:
        violations: list[InvariantViolation] = []
        violations.extend(self._question_answered_requires_link(belief_base))
        violations.extend(self._hypothesis_supported_requires_evidence(belief_base))
        violations.extend(self._hypothesis_refuted_requires_evidence(belief_base))
        violations.extend(self._evidence_linked_requires_relation(belief_base))
        violations.extend(self._evidence_datapoint_requires_source(belief_base))
        violations.extend(self._gap_resolved_requires_evidence(belief_base))
        violations.extend(self._conflict_resolved_requires_resolution(belief_base))
        violations.extend(self._assumption_non_defeasible_challenge(belief_base))
        return violations

    def check_concept(self, uri: str, concept_type: str, belief_base: BeliefBase) -> list[InvariantViolation]:
        return [violation for violation in self.check_all(belief_base) if violation.concept_uri == uri and violation.concept_type == concept_type]

    def _question_answered_requires_link(self, belief_base: BeliefBase) -> list[InvariantViolation]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri WHERE {
          ?uri a fin:EpistemicQuestion ;
               fin:status "Answered" .
          FILTER NOT EXISTS { ?uri fin:answeredBy ?h }
        }
        """
        return [
            InvariantViolation(row["uri"], "EpistemicQuestion", "answered_requires_answeredBy", "Answered question without answeredBy link.")
            for row in belief_base.select(query, target="workbench")
        ]

    def _hypothesis_supported_requires_evidence(self, belief_base: BeliefBase) -> list[InvariantViolation]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri WHERE {
          ?uri a fin:EpistemicHypothesis ;
               fin:status "Supported" .
          FILTER NOT EXISTS { ?uri fin:supportedBy ?e }
        }
        """
        return [
            InvariantViolation(row["uri"], "EpistemicHypothesis", "supported_requires_evidence", "Supported hypothesis without supporting evidence.")
            for row in belief_base.select(query, target="workbench")
        ]

    def _hypothesis_refuted_requires_evidence(self, belief_base: BeliefBase) -> list[InvariantViolation]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri WHERE {
          ?uri a fin:EpistemicHypothesis ;
               fin:status "Refuted" .
          FILTER NOT EXISTS { ?uri fin:contradictedBy ?e }
        }
        """
        return [
            InvariantViolation(row["uri"], "EpistemicHypothesis", "refuted_requires_evidence", "Refuted hypothesis without contradictory evidence.")
            for row in belief_base.select(query, target="workbench")
        ]

    def _evidence_linked_requires_relation(self, belief_base: BeliefBase) -> list[InvariantViolation]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri WHERE {
          ?uri a fin:EpistemicEvidence ;
               fin:status "Linked" .
          FILTER NOT EXISTS { { ?uri fin:supportsHypothesis ?h } UNION { ?uri fin:contradictsHypothesis ?h } }
        }
        """
        return [
            InvariantViolation(row["uri"], "EpistemicEvidence", "linked_requires_target", "Linked evidence without support/contradiction target.")
            for row in belief_base.select(query, target="workbench")
        ]

    def _evidence_datapoint_requires_source(self, belief_base: BeliefBase) -> list[InvariantViolation]:
        query = f"""
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri WHERE {{
          ?uri a fin:EpistemicEvidence ;
               fin:modality "{EvidenceModality.DATA_POINT.value}" .
          FILTER NOT EXISTS {{ ?uri fin:sourceUrl ?source }}
        }}
        """
        return [
            InvariantViolation(row["uri"], "EpistemicEvidence", "datapoint_requires_source", "DataPoint evidence without source.")
            for row in belief_base.select(query, target="workbench")
        ]

    def _gap_resolved_requires_evidence(self, belief_base: BeliefBase) -> list[InvariantViolation]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri WHERE {
          ?uri a fin:EpistemicGap ;
               fin:status "Resolved" .
          FILTER NOT EXISTS { ?uri fin:resolvedByEvidence ?e }
        }
        """
        return [
            InvariantViolation(row["uri"], "EpistemicGap", "resolved_requires_evidence", "Resolved gap without resolver evidence.")
            for row in belief_base.select(query, target="workbench")
        ]

    def _conflict_resolved_requires_resolution(self, belief_base: BeliefBase) -> list[InvariantViolation]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri WHERE {
          ?uri a fin:EpistemicConflict ;
               fin:status "Resolved" .
          FILTER NOT EXISTS { ?uri fin:conflictResolution ?resolution }
        }
        """
        return [
            InvariantViolation(row["uri"], "EpistemicConflict", "resolved_requires_resolution", "Resolved conflict without resolution.")
            for row in belief_base.select(query, target="workbench")
        ]

    def _assumption_non_defeasible_challenge(self, belief_base: BeliefBase) -> list[InvariantViolation]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri WHERE {
          ?uri a fin:EpistemicAssumption ;
               fin:defeasible false ;
               fin:status ?status ;
               fin:challengedByEvidence ?e .
        }
        """
        violations = [
            InvariantViolation(row["uri"], "EpistemicAssumption", "strict_assumption_challenged", "Non-defeasible assumption challenged by evidence.")
            for row in belief_base.select(query, target="workbench")
        ]
        for violation in violations:
            self.workbench_api.create_concept(
                "EpistemicConflict",
                "auto_conflict",
                {
                    "description": f"Challenge against strict assumption {violation.concept_uri}",
                    "severity": ConflictSeverity.CRITICAL.value,
                    "status": ConflictStatus.ACTIVE.value,
                },
                links=[("fin:conflictBetween", violation.concept_uri)],
            )
            self.workbench_api.transition_concept(
                violation.concept_uri,
                AssumptionStatus.CHALLENGED.value,
            )
        return violations
