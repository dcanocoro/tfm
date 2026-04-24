from typing import List, Optional

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.epistemic.invariants import InvariantChecker
from app.agent.symbolic.epistemic.registry import REGISTRY
from app.agent.symbolic.planning.heuristics import HeuristicFunction
from app.agent.symbolic.planning.sufficiency_evaluator import SufficiencyEvaluator
from app.agent.symbolic.workbench.api import WorkbenchAPI
from app.agent.symbolic.workbench.models import WorkbenchSnapshot


class WorkbenchSnapshotBuilder:
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base
        self.heuristic = HeuristicFunction()
        self.sufficiency = SufficiencyEvaluator()
        self.invariant_checker = InvariantChecker(WorkbenchAPI(belief_base))

    def build(self) -> WorkbenchSnapshot:
        snapshot = WorkbenchSnapshot()

        context_uri = self._get_context_uri()
        if not context_uri:
            return snapshot

        snapshot.latest_user_message = self._fetch_latest_user_message(context_uri)
        snapshot.execution_history = self._fetch_execution_history(context_uri)
        snapshot.root_question = self._fetch_root_question()
        snapshot.subquestions = self._fetch_subquestions()
        snapshot.hypotheses = self._fetch_hypotheses()
        snapshot.conflicts = self._fetch_conflicts()
        snapshot.active_draft_exists = self._has_draft_response()
        snapshot.has_final_answer, snapshot.active_response_type = self._fetch_final_answer_state()
        snapshot.heuristic = self.heuristic.evaluate(self.belief_base)
        snapshot.sufficiency = self.sufficiency.evaluate(self.belief_base)
        snapshot.epistemic_summary = self._epistemic_summary()
        snapshot.active_hypotheses = self._fetch_active_hypotheses()
        snapshot.open_gaps = self._fetch_open_gaps()
        snapshot.active_conflicts = self._fetch_active_conflicts()
        snapshot.invariant_violations = self.invariant_checker.check_all(self.belief_base)
        return snapshot

    def summarize(
        self,
        snapshot: Optional[WorkbenchSnapshot] = None,
        previous: Optional[WorkbenchSnapshot] = None,
    ) -> dict:
        current = snapshot or self.build()
        previous = previous or WorkbenchSnapshot()
        current_hypotheses = self._labels(current.active_hypotheses, "content")
        current_gaps = self._labels(current.open_gaps, "description")
        current_conflicts = self._labels(current.active_conflicts, "description")
        current_hypothesis_map = self._index_by_uri(current.hypotheses)
        previous_hypothesis_map = self._index_by_uri(previous.hypotheses)
        current_conflict_map = self._index_by_uri(current.conflicts)
        previous_conflict_map = self._index_by_uri(previous.conflicts)
        current_subquestion_map = self._index_by_uri(current.subquestions)
        previous_subquestion_map = self._index_by_uri(previous.subquestions)
        best_supported = self._best_supported_hypothesis(current.hypotheses)
        return {
            "root_question": current.root_question or {},
            "active_hypotheses": current_hypotheses[:3],
            "open_gaps": current_gaps[:3],
            "active_conflicts": current_conflicts[:3],
            "sufficiency": {
                "sufficient": bool(current.sufficiency.sufficient) if current.sufficiency else False,
                "failing_condition": current.sufficiency.failing_condition if current.sufficiency else None,
            },
            "counts": {
                "hypotheses": len(current.active_hypotheses),
                "gaps": len(current.open_gaps),
                "conflicts": len(current.active_conflicts),
                "invariants": len(current.invariant_violations),
            },
            "changes": {
                "new_questions": self._new_items([current.root_question] if current.root_question else [], [previous.root_question] if previous.root_question else [], "content"),
                "new_hypotheses": self._new_items(current.hypotheses, previous.hypotheses, "content"),
                "new_gaps": self._new_items(current.open_gaps, previous.open_gaps, "description"),
                "new_conflicts": self._new_items(current.conflicts, previous.conflicts, "description"),
                "resolved_conflicts": self._resolved_conflicts(current_conflict_map, previous_conflict_map),
                "answered_subquestions": self._answered_subquestions(current_subquestion_map, previous_subquestion_map),
                "status_changes": self._status_changes(current_hypothesis_map, previous_hypothesis_map) + self._status_changes(current_subquestion_map, previous_subquestion_map),
                "answer_committed": bool(current.has_final_answer and not previous.has_final_answer),
            },
            "best_supported_hypothesis": best_supported,
        }

    def _labels(self, rows: List[dict], key: str) -> List[str]:
        return [str(row.get(key)) for row in rows if row.get(key)]

    def _index_by_uri(self, rows: List[dict]) -> dict[str, dict]:
        return {str(row["uri"]): row for row in rows if row.get("uri")}

    def _new_items(self, current_rows: List[dict], previous_rows: List[dict], label_key: str) -> List[str]:
        previous_labels = {str(row.get(label_key)) for row in previous_rows if row.get(label_key)}
        return [str(row.get(label_key)) for row in current_rows if row.get(label_key) and str(row.get(label_key)) not in previous_labels][:3]

    def _resolved_conflicts(self, current: dict[str, dict], previous: dict[str, dict]) -> List[str]:
        resolved = []
        for uri, previous_row in previous.items():
            current_row = current.get(uri)
            if previous_row.get("status") == "Active" and current_row and current_row.get("status") == "Resolved":
                resolved.append(str(current_row.get("description") or uri))
        return resolved[:3]

    def _answered_subquestions(self, current: dict[str, dict], previous: dict[str, dict]) -> List[str]:
        answered = []
        for uri, current_row in current.items():
            previous_status = (previous.get(uri) or {}).get("status")
            if previous_status != "Answered" and current_row.get("status") == "Answered":
                answered.append(str(current_row.get("content") or uri))
        return answered[:3]

    def _status_changes(self, current: dict[str, dict], previous: dict[str, dict]) -> List[dict]:
        changes = []
        for uri, current_row in current.items():
            previous_row = previous.get(uri)
            if not previous_row:
                continue
            old_status = previous_row.get("status")
            new_status = current_row.get("status")
            if old_status != new_status:
                changes.append(
                    {
                        "uri": uri,
                        "label": current_row.get("content") or current_row.get("description") or uri,
                        "from": old_status,
                        "to": new_status,
                    }
                )
        return changes[:5]

    def _best_supported_hypothesis(self, rows: List[dict]) -> dict:
        supported = [row for row in rows if row.get("status") == "Supported"]
        if not supported:
            return {}
        supported.sort(key=lambda row: float(row.get("confidence") or 0.0), reverse=True)
        best = supported[0]
        return {
            "uri": best.get("uri"),
            "content": best.get("content"),
            "confidence": float(best.get("confidence") or 0.0),
        }

    def _get_context_uri(self) -> Optional[str]:
        session_uri = self.belief_base.get_session_uri()
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?ctx WHERE {{ <{session_uri}> ex:hasDeliberativeContext ?ctx }} LIMIT 1
        """
        rows = self.belief_base.select(query, target="world")
        if rows:
            return rows[0]["ctx"]
        return None

    def _fetch_latest_user_message(self, context_uri: str) -> Optional[str]:
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?text WHERE {{
          <{context_uri}> ex:latestUserMessage ?m .
          ?m ex:text ?text .
        }} LIMIT 1
        """
        rows = self.belief_base.select(query, target="workbench")
        if not rows:
            return None
        return rows[0].get("text")

    def _has_draft_response(self) -> bool:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        ASK {
            ?d a fin:AgentResponse ;
               fin:answerStatus "Draft" .
        }
        """
        return bool(self.belief_base.ask(query, target="world"))

    def _fetch_final_answer_state(self) -> tuple[bool, Optional[str]]:
        query = """
        PREFIX ex: <http://fin-agent.org/memory/>
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?response_type WHERE {
            ?s a ex:Session ; ex:hasAnswer ?a .
            ?a a fin:AgentResponse ;
               fin:answerStatus ?status .
            OPTIONAL { ?a fin:responseType ?response_type }
            FILTER(STR(?status) = "Delivered")
        } LIMIT 1
        """
        rows = self.belief_base.select(query, target="world")
        if not rows:
            return False, None
        return True, rows[0].get("response_type")

    def _fetch_execution_history(self, context_uri: str) -> List[str]:
        query = f"""
        PREFIX ex: <http://fin-agent.org/memory/>
        SELECT ?operator_id ?idx WHERE {{
            <{context_uri}> ex:hasExecutionStep ?step .
            ?step ex:operatorId ?operator_id ;
                  ex:stepIndex ?idx .
        }}
        ORDER BY ASC(?idx)
        """
        rows = self.belief_base.select(query, target="workbench")
        history: List[str] = []
        for row in rows:
            op_id = row.get("operator_id")
            if op_id:
                history.append(str(op_id))
        return history

    def _fetch_root_question(self) -> Optional[dict]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?content ?status ?questionType WHERE {
            ?uri a fin:EpistemicQuestion ;
                 fin:content ?content ;
                 fin:status ?status ;
                 fin:questionType ?questionType .
            FILTER NOT EXISTS { ?uri a fin:EpistemicSubQuestion }
        }
        LIMIT 1
        """
        rows = self.belief_base.select(query, target="workbench")
        return dict(rows[0]) if rows else None

    def _fetch_subquestions(self) -> List[dict]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?content ?status ?coverage WHERE {
            ?uri a fin:EpistemicSubQuestion ;
                 fin:content ?content ;
                 fin:status ?status .
            OPTIONAL { ?uri fin:coverageDelta ?coverage }
        }
        ORDER BY DESC(?coverage) ?uri
        """
        return [dict(row) for row in self.belief_base.select(query, target="workbench")]

    def _fetch_hypotheses(self) -> List[dict]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?content ?confidence ?status WHERE {
            ?uri a fin:EpistemicHypothesis ;
                 fin:content ?content ;
                 fin:status ?status .
            OPTIONAL { ?uri fin:confidence ?confidence }
        }
        ORDER BY DESC(?confidence) ?uri
        """
        return [
            {
                "uri": row.get("uri"),
                "content": row.get("content"),
                "confidence": float(row.get("confidence") or 0.0),
                "status": row.get("status"),
            }
            for row in self.belief_base.select(query, target="workbench")
        ]

    def _fetch_conflicts(self) -> List[dict]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?description ?severity ?status ?resolution WHERE {
            ?uri a fin:EpistemicConflict ;
                 fin:description ?description ;
                 fin:severity ?severity ;
                 fin:status ?status .
            OPTIONAL { ?uri fin:conflictResolution ?resolution }
        }
        ORDER BY ?uri
        """
        return [dict(row) for row in self.belief_base.select(query, target="workbench")]

    def _epistemic_summary(self) -> dict[str, int]:
        summary: dict[str, int] = {}
        for spec in REGISTRY.iter_specs():
            summary[spec.type_id] = self.belief_base.count(
                f"SELECT (COUNT(?node) AS ?count) WHERE {{ ?node a <{spec.rdf_class.replace('fin:', 'http://fin-agent.org/ontology/')}> . }}",
                target="workbench",
            )
        return summary

    def _fetch_active_hypotheses(self) -> List[dict]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?content ?confidence ?status WHERE {
            ?uri a fin:EpistemicHypothesis ;
                 fin:content ?content ;
                 fin:status ?status .
            OPTIONAL { ?uri fin:confidence ?confidence }
            FILTER(STR(?status) IN ("Open", "Supported", "Uncertain", "Challenged"))
        }
        ORDER BY DESC(?confidence) ?uri
        """
        rows = self.belief_base.select(query, target="workbench")
        return [
            {
                "uri": row.get("uri"),
                "content": row.get("content"),
                "confidence": float(row.get("confidence") or 0.0),
                "status": row.get("status"),
            }
            for row in rows
        ]

    def _fetch_open_gaps(self) -> List[dict]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?description ?criticality ?status WHERE {
            ?uri a fin:EpistemicGap ;
                 fin:description ?description ;
                 fin:criticality ?criticality ;
                 fin:status ?status .
            FILTER(STR(?status) = "Open")
        }
        ORDER BY ?criticality ?uri
        """
        return [dict(row) for row in self.belief_base.select(query, target="workbench")]

    def _fetch_active_conflicts(self) -> List[dict]:
        query = """
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?uri ?description ?severity ?status WHERE {
            ?uri a fin:EpistemicConflict ;
                 fin:description ?description ;
                 fin:severity ?severity ;
                 fin:status ?status .
            FILTER(STR(?status) = "Active")
        }
        ORDER BY ?severity ?uri
        """
        return [dict(row) for row in self.belief_base.select(query, target="workbench")]
