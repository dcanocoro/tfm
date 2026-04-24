"""
semantic_exec.py  Semantic Executor
===================================
Orchestrates the active deliberative pipeline.

Pipeline
--------
1. **Bind**      SPARQL argument query + binding strategies.
2. **Execute**   call the registered tool via ToolExecutor.
3. **Apply**     validate epistemic payload shape and apply epistemic effects.
4. **Append**    record the executed operator in workbench history.
"""

import logging
import time
import json
from typing import Any, Dict, List

from app.agent.common.executor import ToolExecutor
from app.agent.common.memory.belief import BeliefBase
from app.agent.common.memory.state import Action
from app.agent.symbolic.epistemic.invariants import InvariantChecker
from app.agent.symbolic.epistemic.payload import OperatorOutput
from app.agent.symbolic.knowledge_model import InputBinding, OperatorSpec
from app.agent.symbolic.workbench.api import WorkbenchAPI

logger = logging.getLogger(__name__)


class SemanticExecutor:
    def __init__(self, tool_executor: ToolExecutor, belief_base: BeliefBase) -> None:
        self.tool_executor = tool_executor
        self.belief_base = belief_base
        self.workbench_api = WorkbenchAPI(belief_base)
        self.invariant_checker = InvariantChecker(self.workbench_api)
        self.last_execution_summary: Dict[str, Any] = {}

    async def execute_operator(self, operator: OperatorSpec) -> str:
        """Runs the active Bind -> Execute -> Apply -> Append pipeline."""
        started = time.perf_counter()
        summary: Dict[str, Any] = {
            "operator": operator.id,
            "tool_name": operator.tool_name,
            "binding_summary": {},
            "tool_summary": {},
            "epistemic_delta": {},
            "narrative": None,
            "diagnostics": [],
            "validation_summary": {"status": "pending"},
            "invariant_summary": {"count": 0, "violations": []},
            "timing_ms": None,
        }
        logger.debug("Binding arguments for operator '%s'...", operator.id)
        try:
            tool_args = self._bind_arguments(
                operator.argument_query,
                operator.inputs,
                preferred_target=operator.argument_query_target,
            )
            summary["binding_summary"] = self._binding_summary(tool_args)
            logger.debug("Bound args for '%s': %s", operator.id, summary["binding_summary"])
        except Exception as exc:
            logger.error("Binding failed for '%s': %s", operator.id, exc)
            summary["validation_summary"] = {"status": "binding_error", "error": str(exc)}
            summary["timing_ms"] = round((time.perf_counter() - started) * 1000, 2)
            self.last_execution_summary = summary
            return f"Binding Error: {exc}"

        action = Action(tool_name=operator.tool_name, tool_args=tool_args)
        try:
            raw_result_str = await self.tool_executor.aexecute(action)
        except Exception as exc:
            logger.error("Tool execution failed for '%s': %s", operator.tool_name, exc)
            summary["tool_summary"] = {"status": "error", "error": str(exc)}
            summary["validation_summary"] = {"status": "tool_error", "error": str(exc)}
            summary["timing_ms"] = round((time.perf_counter() - started) * 1000, 2)
            self.last_execution_summary = summary
            return f"Tool Error: {exc}"

        if self._is_tool_error_result(raw_result_str):
            logger.error("Tool returned error-like payload for '%s': %s", operator.tool_name, raw_result_str)
            summary["tool_summary"] = {"status": "error", "summary": str(raw_result_str)[:200]}
            summary["validation_summary"] = {"status": "tool_error", "error": str(raw_result_str)[:200]}
            summary["timing_ms"] = round((time.perf_counter() - started) * 1000, 2)
            self.last_execution_summary = summary
            return f"Tool Error: {raw_result_str}"

        raw_payload = self._decode_json_payload(raw_result_str)
        trace_payload = raw_payload.get("trace") if isinstance(raw_payload, dict) else {}
        summary["tool_summary"] = self._tool_summary(operator, raw_payload, trace_payload)
        summary["diagnostics"] = self._diagnostics(operator, raw_payload, trace_payload)

        if operator.output_contract not in {"epistemic", "epistemic+narrative"}:
            summary["validation_summary"] = {"status": "unsupported_output_contract", "contract": operator.output_contract}
            summary["timing_ms"] = round((time.perf_counter() - started) * 1000, 2)
            self.last_execution_summary = summary
            return (
                f"Unsupported Output Contract: operator '{operator.id}' uses "
                f"'{operator.output_contract}', but only epistemic contracts are supported."
            )

        try:
            operator_output = OperatorOutput.model_validate_json(raw_result_str)
            effect_summary = self._apply_epistemic_effects(operator_output, operator)
            self._append_execution_step(operator.id)
            summary["epistemic_delta"] = effect_summary["epistemic_delta"]
            summary["validation_summary"] = {"status": "ok"}
            summary["invariant_summary"] = effect_summary["invariant_summary"]
            summary["binding_summary"] = self._binding_summary(tool_args, trace_payload)
            summary["narrative"] = self._resolve_narrative(operator, trace_payload, summary["binding_summary"], summary["epistemic_delta"])
            summary["tool_summary"]["llm_summary"] = self._llm_summary(operator, trace_payload, summary["epistemic_delta"])
            if trace_payload.get("llm_prompt") is not None:
                summary["tool_summary"]["llm_prompt"] = trace_payload.get("llm_prompt")
            if trace_payload.get("llm_response") is not None:
                summary["tool_summary"]["llm_response"] = trace_payload.get("llm_response")
        except Exception as exc:
            logger.error("Semantic effect application failed for '%s': %s", operator.id, exc)
            summary["validation_summary"] = {"status": "lifting_error", "error": str(exc)}
            summary["timing_ms"] = round((time.perf_counter() - started) * 1000, 2)
            self.last_execution_summary = summary
            return f"Lifting Error: {exc}"

        summary["timing_ms"] = round((time.perf_counter() - started) * 1000, 2)
        self.last_execution_summary = summary
        logger.info(
            "Operator '%s' executed via '%s' in %.2f ms with semantics=%s diagnostics=%s invariants=%d",
            operator.id,
            operator.tool_name,
            summary["timing_ms"],
            summary["narrative"],
            summary["diagnostics"],
            summary["invariant_summary"]["count"],
        )
        return raw_result_str

    def _apply_epistemic_effects(self, operator_output: OperatorOutput, operator: OperatorSpec) -> Dict[str, Any]:
        created_in_batch: Dict[str, str] = {}
        created_items: List[Dict[str, Any]] = []
        transitioned_items: List[Dict[str, Any]] = []
        linked_items: List[Dict[str, Any]] = []
        for effect in operator_output.epistemic.effects:
            if effect.action == "create":
                uri = self.workbench_api.create_concept(effect.concept_type, effect.local_id, effect.attributes)
                created_in_batch[effect.local_id] = uri
                created_items.append(
                    {
                        "type": effect.concept_type,
                        "uri": uri,
                        "label": self._effect_label(effect.attributes, effect.local_id, effect.concept_type),
                    }
                )
            elif effect.action == "link":
                link_summary = self._summarize_link(effect.source_ref, effect.predicate, effect.target_ref, created_in_batch)
                self.workbench_api.link_concepts(
                    self.workbench_api.resolve_local_ref(effect.source_ref, created_in_batch),
                    effect.predicate,
                    self.workbench_api.resolve_local_ref(effect.target_ref, created_in_batch),
                )
                if link_summary is not None:
                    linked_items.append(link_summary)
            elif effect.action == "transition":
                concept_uri = self.workbench_api.resolve_local_ref(effect.concept_ref, created_in_batch)
                previous_state = self._concept_snapshot(concept_uri)
                self.workbench_api.transition_concept(concept_uri, effect.new_status, effect.metadata)
                if bool((effect.metadata or {}).get("cascade_retraction")):
                    self.workbench_api.cascade_retraction(concept_uri)
                transitioned_items.append(self._summarize_transition(concept_uri, previous_state, effect.new_status, effect.metadata))
            else:
                raise ValueError(f"Unsupported epistemic effect action '{effect.action}' for operator '{operator.id}'.")

        self.workbench_api.clear_invariant_violations()
        violations = self.invariant_checker.check_all(self.belief_base)
        if violations:
            logger.warning(
                "Operator '%s' produced %d invariant violations: %s",
                operator.id,
                len(violations),
                [(violation.rule, violation.concept_uri) for violation in violations],
            )
        for violation in violations:
            self.workbench_api.record_invariant_violation(
                violation.concept_uri,
                violation.rule,
                violation.detail,
            )
        return {
            "epistemic_delta": {
                "created": created_items[:5],
                "transitioned": transitioned_items[:5],
                "linked": linked_items[:5],
                "counts": {
                    "created": len(created_items),
                    "transitioned": len(transitioned_items),
                    "linked": len(linked_items),
                },
            },
            "invariant_summary": {
                "count": len(violations),
                "violations": [
                    {"rule": violation.rule, "concept_uri": violation.concept_uri, "detail": violation.detail}
                    for violation in violations
                ][:5],
            },
        }

    def _append_execution_step(self, operator_id: str) -> None:
        self.workbench_api.append_execution_step(operator_id)

    def _is_tool_error_result(self, raw_result: Any) -> bool:
        if not isinstance(raw_result, str):
            return False
        lowered = raw_result.strip().lower()
        error_prefixes = (
            "error:",
            "error calling",
            "error executing",
            "binding error:",
            "tool error:",
            "lifting error:",
            "unsupported output contract:",
        )
        return lowered.startswith(error_prefixes)

    def _bind_arguments(
        self,
        query: str,
        inputs: List[InputBinding],
        preferred_target: str = "union",
    ) -> Dict[str, Any]:
        """Executes the SPARQL argument query and applies binding strategies."""
        results = self.belief_base.select(query, preferred_target=preferred_target)
        bound_args: Dict[str, Any] = {}

        if not results:
            logger.warning("Argument query returned no results for inputs: %s", inputs)

        for binding in inputs:
            arg_name = binding.arg_name
            query_var = binding.query_variable
            strategy = binding.strategy
            values = [row.get(query_var) for row in results if row.get(query_var) is not None]

            if strategy == "UNIQUE":
                if len(values) == 0:
                    raise ValueError(f"Strategy UNIQUE failed for '{arg_name}': no values found.")
                if len(set(values)) > 1:
                    raise ValueError(
                        f"Strategy UNIQUE failed for '{arg_name}': multiple values found: {set(values)}."
                    )
                bound_args[arg_name] = values[0]
            elif strategy == "FIRST":
                if values:
                    bound_args[arg_name] = values[0]
            elif strategy in ("ALL", "COLLECT"):
                bound_args[arg_name] = values
            elif strategy == "COALESCE":
                if values:
                    bound_args[arg_name] = values[0]
            else:
                raise ValueError(f"Unknown binding strategy '{strategy}' for argument '{arg_name}'.")

        return bound_args

    def preview_binding(self, operator: OperatorSpec) -> Dict[str, Any]:
        tool_args = self._bind_arguments(
            operator.argument_query,
            operator.inputs,
            preferred_target=operator.argument_query_target,
        )
        return self._binding_summary(tool_args, {})

    def _binding_summary(self, tool_args: Dict[str, Any], trace_payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
        trace_payload = trace_payload or {}
        focus = trace_payload.get("focus_target") or {}
        semantic_args = {
            key: (json.dumps(value, default=str, ensure_ascii=False)[:120] if isinstance(value, (dict, list)) else str(value)[:120])
            for key, value in tool_args.items()
        }
        return {
            "arg_names": sorted(tool_args.keys()),
            "arg_count": len(tool_args),
            "args": semantic_args,
            "focus_target": {
                "uri": focus.get("uri") or tool_args.get("target_uri") or tool_args.get("question_uri") or tool_args.get("conflict_uri"),
                "content": focus.get("content") or tool_args.get("target_text") or tool_args.get("user_input"),
                "type": focus.get("type") or tool_args.get("target_type") or focus.get("kind"),
                "coverage_before": focus.get("coverage_before"),
                "coverage_after": focus.get("coverage_after"),
            },
        }

    def _decode_json_payload(self, raw_result_str: str) -> Dict[str, Any]:
        try:
            value = json.loads(raw_result_str)
        except Exception:
            return {}
        return value if isinstance(value, dict) else {}

    def _resolve_narrative(
        self,
        operator: OperatorSpec,
        trace_payload: Dict[str, Any],
        binding_summary: Dict[str, Any],
        epistemic_delta: Dict[str, Any],
    ) -> str:
        if operator.id == "Frame":
            created = trace_payload.get("created_items") or {}
            question = (created.get("questions") or [binding_summary.get("focus_target", {}).get("content")])[0]
            hypotheses = ", ".join((created.get("hypotheses") or [])[:2])
            subquestions = len(created.get("subquestions") or [])
            if hypotheses:
                return f'Frame: "{question}" con {subquestions} subpreguntas e hipótesis como {hypotheses}.'
            return f'Frame: "{question}" con {subquestions} subpreguntas.'
        if operator.id == "Probe":
            focus = trace_payload.get("focus_target") or binding_summary.get("focus_target") or {}
            target_text = focus.get("content") or focus.get("uri") or "target desconocido"
            evidence_count = int(trace_payload.get("result_count") or 0)
            return f'Probe: gathered {evidence_count} evidence items for "{target_text}".'
        if operator.id == "Synthesize":
            parts = []
            transitions = epistemic_delta.get("transitioned") or []
            created = epistemic_delta.get("created") or []
            hyp_changes = [item for item in transitions if self._is_hypothesis_uri(item.get("uri"))][:2]
            for item in hyp_changes:
                confidence = f"({item['confidence']:.2f})" if isinstance(item.get("confidence"), (float, int)) else ""
                parts.append(f"{item.get('label')} {item.get('from')}→{item.get('to')}{confidence}")
            counts = self._count_created_by_type(created)
            if counts.get("EpistemicWarrant"):
                parts.append(f"+{counts['EpistemicWarrant']} warrant")
            if counts.get("EpistemicGap"):
                parts.append(f"+{counts['EpistemicGap']} gap")
            if counts.get("EpistemicConflict"):
                parts.append(f"+{counts['EpistemicConflict']} conflict")
            question_transition = next((item for item in transitions if self._is_question_uri(item.get("uri"))), None)
            if question_transition:
                parts.append(f'question {question_transition.get("from")}→{question_transition.get("to")}')
            return "Synthesize: " + " | ".join(parts) if parts else "Synthesize: sin cambios epistémicos relevantes."
        if operator.id == "Reconsider":
            parts = []
            transitions = epistemic_delta.get("transitioned") or []
            for item in transitions:
                if self._is_conflict_uri(item.get("uri")):
                    parts.append(f'conflict {item.get("from")}→{item.get("to")}')
                elif self._is_hypothesis_uri(item.get("uri")):
                    rationale = item.get("rationale")
                    if rationale:
                        parts.append(f'{item.get("label")} {item.get("from")}→{item.get("to")} rationale="{str(rationale)[:80]}"')
                    else:
                        parts.append(f'{item.get("label")} {item.get("from")}→{item.get("to")}')
            return "Reconsider: " + " | ".join(parts[:3]) if parts else "Reconsider: sin resolución explícita."
        if operator.id == "CommitAnswer":
            preview = str(trace_payload.get("answer_preview") or "").strip()
            return f"CommitAnswer: {preview}" if preview else "CommitAnswer: respuesta final comprometida."
        narrative = str(trace_payload.get("narrative") or "").strip()
        return narrative or f"{operator.id} ejecutó un cambio epistémico."

    def _tool_summary(self, operator: OperatorSpec, raw_payload: Dict[str, Any], trace_payload: Dict[str, Any]) -> Dict[str, Any]:
        trace_payload = trace_payload or {}
        summary = {
            "status": "ok",
            "result_summary": str(raw_payload.get("narrative") or "")[:200],
            "llm_calls": trace_payload.get("llm_calls", 0),
        }
        if operator.id == "Probe":
            result_count = int(trace_payload.get("result_count") or 0)
            search_results = int(trace_payload.get("search_results") or 0)
            llm_calls = int(trace_payload.get("llm_calls") or 0)
            if result_count == 0:
                summary["status"] = "silent_degradation" if llm_calls == 0 else "partial"
            summary["candidate_results"] = search_results
            summary["evidence_items"] = trace_payload.get("evidence_items") or []
        if operator.id == "CommitAnswer":
            summary["answer_preview"] = trace_payload.get("answer_preview")
            summary["answer_full"] = trace_payload.get("answer_full")
            if trace_payload.get("answer_preview"):
                summary["result_summary"] = str(trace_payload.get("answer_preview"))
        return summary

    def _llm_summary(self, operator: OperatorSpec, trace_payload: Dict[str, Any], epistemic_delta: Dict[str, Any]) -> str:
        llm_calls = int(trace_payload.get("llm_calls") or 0)
        if llm_calls <= 0:
            return ""
        if operator.id == "Probe":
            return f"LLM evaluó {llm_calls} resultados."
        if operator.id == "Synthesize":
            transitions = len(epistemic_delta.get("transitioned") or [])
            conflicts = len([item for item in (epistemic_delta.get("created") or []) if item.get("type") == "EpistemicConflict"])
            return f"LLM sintetizó {transitions} cambios y {conflicts} conflictos."
        if operator.id == "Reconsider":
            return f"LLM reconsideró {len(trace_payload.get('retractions') or [])} hipótesis."
        if operator.id == "CommitAnswer":
            return f"LLM redactó la respuesta final en {llm_calls} intento(s)."
        if operator.id == "Frame":
            created = trace_payload.get("created_items") or {}
            return f"LLM formuló {len(created.get('subquestions') or [])} subpreguntas y {len(created.get('hypotheses') or [])} hipótesis."
        return f"LLM participó en {llm_calls} llamada(s)."

    def _diagnostics(self, operator: OperatorSpec, raw_payload: Dict[str, Any], trace_payload: Dict[str, Any]) -> List[str]:
        diagnostics: List[str] = []
        if operator.id != "Probe":
            return diagnostics
        search_results = int(trace_payload.get("search_results") or 0)
        result_count = int(trace_payload.get("result_count") or 0)
        llm_calls = int(trace_payload.get("llm_calls") or 0)
        duplicate_sources_skipped = int(trace_payload.get("duplicate_sources_skipped") or 0)
        non_actionable = int(trace_payload.get("non_actionable_results") or 0)
        if search_results == 0:
            diagnostics.append("empty_search")
        if duplicate_sources_skipped:
            diagnostics.append("duplicate_sources_skipped")
        if non_actionable:
            diagnostics.append("non_actionable_evidence")
        if llm_calls == 0:
            diagnostics.append("llm_not_invoked")
        if result_count == 0 and search_results > 0:
            diagnostics.append("transition_without_new_evidence")
            diagnostics.append("probe_weak_signal")
        return diagnostics

    def _effect_label(self, attributes: Dict[str, Any], fallback_id: str, concept_type: str) -> str:
        for key in ("content", "description", "rule"):
            value = attributes.get(key)
            if value:
                return str(value)
        return f"{concept_type}:{fallback_id}"

    def _summarize_link(self, source_ref: str, predicate: str, target_ref: str, created_in_batch: Dict[str, str]) -> Dict[str, Any] | None:
        predicate_label = predicate.split(":")[-1] if ":" in predicate else predicate.rsplit("/", 1)[-1]
        meaningful = {"answeredBy", "supportedBy", "contradictedBy", "supportsHypothesis", "contradictsHypothesis", "conflictBetween", "blocksHypothesis", "connectsHypothesis"}
        if predicate_label not in meaningful:
            return None
        return {
            "predicate": predicate_label,
            "source": self._describe_ref(source_ref),
            "target": self._describe_ref(target_ref),
        }

    def _summarize_transition(self, concept_uri: str, previous_state: Dict[str, Any], new_status: str | None, metadata: Dict[str, Any]) -> Dict[str, Any]:
        label = previous_state.get("label") or concept_uri
        return {
            "uri": concept_uri,
            "label": label,
            "from": previous_state.get("status"),
            "to": new_status or previous_state.get("status"),
            "confidence": metadata.get("confidence"),
            "coverage_delta": metadata.get("coverageDelta"),
            "resolution": metadata.get("resolution"),
            "rationale": metadata.get("rationale"),
        }

    def _count_created_by_type(self, created_items: List[Dict[str, Any]]) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for item in created_items:
            type_name = str(item.get("type") or "")
            counts[type_name] = counts.get(type_name, 0) + 1
        return counts

    def _is_hypothesis_uri(self, uri: Any) -> bool:
        return isinstance(uri, str) and "EpistemicHypothesis" in uri

    def _is_question_uri(self, uri: Any) -> bool:
        return isinstance(uri, str) and "EpistemicQuestion" in uri and "EpistemicSubQuestion" not in uri

    def _is_conflict_uri(self, uri: Any) -> bool:
        return isinstance(uri, str) and "EpistemicConflict" in uri

    def _concept_snapshot(self, concept_uri: str) -> Dict[str, Any]:
        query = f"""
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?label ?status WHERE {{
          OPTIONAL {{ <{concept_uri}> fin:content ?label }}
          OPTIONAL {{ <{concept_uri}> fin:description ?label }}
          OPTIONAL {{ <{concept_uri}> fin:rule ?label }}
          OPTIONAL {{ <{concept_uri}> fin:status ?status }}
        }}
        LIMIT 1
        """
        rows = self.belief_base.select(query, target="workbench")
        if not rows:
            return {"label": concept_uri, "status": None}
        row = rows[0]
        return {"label": row.get("label") or concept_uri, "status": row.get("status")}

    def _describe_ref(self, ref: str) -> str:
        if ref.startswith("http://") or ref.startswith("https://") or ref.startswith("urn:"):
            snapshot = self._concept_snapshot(ref)
            return str(snapshot.get("label") or ref)
        return ref
