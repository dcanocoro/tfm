"""
semantic_exec.py  Semantic Executor
=====================================
Orchestrates the Bind  Execute  Extract  Validate Lift Merge pipeline.

Pipeline v2
-----------
1. **Bind**       SPARQL argument query + binding strategies.
2. **Execute**    call the registered tool via ToolExecutor.
3. **Normalize**  convert raw tool output to canonical Python objects.
4. **Extract**    (NEW) if extraction_mode != "none", convert text to
                   structured JSON via SemanticExtractor.
5. **Validate**   (NEW) check required_fields + min_confidence.
6. **Lift**       map canonical data to RDF Graph (GraphTemplate).
7. **Merge**      commit to world or workbench depending on validation.
8. **Control**    write control facts to workbench when operator declares them.
"""

import logging
import uuid
from typing import Any, Dict, List, Optional

from app.agent.common.memory.belief import BeliefBase
from app.agent.common.executor import ToolExecutor
from app.agent.common.memory.state import Action
from app.agent.symbolic.epistemic.invariants import InvariantChecker
from app.agent.symbolic.epistemic.payload import OperatorOutput
from app.agent.symbolic.knowledge_model import InputBinding, OperatorSpec
from app.agent.symbolic.ontology_ops.semantic_lifter import SemanticLifter
from app.agent.symbolic.ontology_ops.semantic_extractor import SemanticExtractor
from app.agent.symbolic.ontology_ops.validation import validate_canonical
from app.agent.symbolic.workbench.api import WorkbenchAPI
from app.agent.symbolic.ontology_ops.namespaces import EX, FIN

logger = logging.getLogger(__name__)


def _resolve_merge_target(policy: str) -> str:
    """Maps merge_policy values to BeliefBase graph targets.

    'staging' is treated as 'workbench' to avoid creating a 4th graph.
    """
    if policy in ("world", "workbench"):
        return policy
    if policy == "staging":
        return "workbench"
    return "world"


class SemanticExecutor:
    def __init__(
        self,
        tool_executor: ToolExecutor,
        belief_base: BeliefBase,
        extractor: Optional[SemanticExtractor] = None,
    ) -> None:
        self.tool_executor = tool_executor
        self.belief_base = belief_base
        self.lifter = SemanticLifter(belief_base)
        self.extractor = extractor
        self.workbench_api = WorkbenchAPI(belief_base)
        self.invariant_checker = InvariantChecker(self.workbench_api)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def execute_operator(self, operator: OperatorSpec) -> str:
        """Runs the full Bind  Execute  Extract  Validate  Lift  Merge pipeline.

        Returns the raw tool output string (for logging / ledger recording).
        Returns an error/info string prefixed with the failure phase on any issue.
        """
        run_id = str(uuid.uuid4())[:8]

        # Step 1  Bind
        logger.info("Binding arguments for operator '%s'...", operator.id)
        try:
            tool_args = self._bind_arguments(
                operator.argument_query,
                operator.inputs,
                preferred_target=operator.argument_query_target,
            )
            logger.info("Bound args: %s", tool_args)
        except Exception as exc:
            self._mark_tool_failed()
            logger.error("Binding failed for '%s': %s", operator.id, exc)
            return f"Binding Error: {exc}"

        # Step 2  Execute
        action = Action(tool_name=operator.tool_name, tool_args=tool_args)
        try:
            raw_result_str = await self.tool_executor.aexecute(action)
        except Exception as exc:
            self._mark_tool_failed()
            logger.error("Tool execution failed for '%s': %s", operator.tool_name, exc)
            return f"Tool Error: {exc}"

        if self._is_tool_error_result(raw_result_str):
            self._mark_tool_failed()
            logger.error("Tool returned error-like payload for '%s': %s", operator.tool_name, raw_result_str)
            return f"Tool Error: {raw_result_str}"

        # Steps 37  Normalize  Extract  Validate  Lift  Merge
        try:
            if operator.output_contract in {"epistemic", "epistemic+narrative"}:
                operator_output = OperatorOutput.model_validate_json(raw_result_str)
                self._apply_epistemic_effects(operator_output, operator)
                self._clear_tool_failed()
                self._append_execution_step(operator.id)
                return raw_result_str

            # Step 3  Normalize
            canonical_data = self.lifter.normalize(raw_result_str)

            # Step 4  Extract (if needed)
            if operator.extraction_mode != "none" and self.extractor is not None:
                extracted = await self.extractor.extract(raw_result_str, operator)
                if extracted is None:
                    # Extraction failed completely
                    if operator.staging_on_fail:
                        logger.warning(
                            "Extraction failed for '%s'  lifting raw data to workbench.",
                            operator.id,
                        )
                        output_graph = self.lifter.lift(
                            canonical_data, operator.output_template, run_id,
                            extraction_mode=operator.extraction_mode,
                        )
                        self.belief_base.merge_graph(output_graph, target="workbench")
                        self._append_execution_step(operator.id)
                        return (
                            f"Extraction failed for '{operator.id}'. "
                            f"Raw data ({len(output_graph)} triples) sent to workbench."
                        )
                    return f"Extraction Error: extractor returned None for '{operator.id}'"
                canonical_data = extracted

            # Step 5  Validate
            validation = validate_canonical(canonical_data, operator.output_template)

            if validation.ok:
                # Step 6+7  Lift  Merge to target graph
                merge_target = _resolve_merge_target(operator.merge_policy)
                output_graph = self.lifter.lift(
                    canonical_data, operator.output_template, run_id,
                    extraction_mode=operator.extraction_mode,
                )
                self._replace_session_link_if_needed(operator, merge_target)
                self.belief_base.merge_graph(output_graph, target=merge_target)
                self._write_all_control_facts(operator, run_id)
                self._clear_tool_failed()
                self._append_execution_step(operator.id)
                logger.info(
                    "Operator '%s' produced %d triples merged into %s graph.",
                    operator.id, len(output_graph), merge_target,
                )
            else:
                # Validation failed
                if operator.staging_on_fail:
                    output_graph = self.lifter.lift(
                        canonical_data, operator.output_template, run_id,
                        extraction_mode=operator.extraction_mode,
                    )
                    self.belief_base.merge_graph(output_graph, target="workbench")
                    errors_str = "; ".join(validation.errors[:5])
                    logger.warning(
                        "Operator '%s': validation failed  %d triples sent to workbench. Errors: %s",
                        operator.id, len(output_graph), errors_str,
                    )
                    if self._has_meaningful_output(canonical_data):
                        self._write_all_control_facts(operator, run_id, override_value="partial")
                    self._append_execution_step(operator.id)
                    return (
                        f"Lifted to workbench due to validation errors: {errors_str}"
                    )
                else:
                    errors_str = "; ".join(validation.errors[:5])
                    logger.error(
                        "Operator '%s': validation failed and staging_on_fail=False. Errors: %s",
                        operator.id, errors_str,
                    )
                    return f"Validation Error: {errors_str}"

        except Exception as exc:
            self._mark_tool_failed()
            logger.error("Semantic lifting failed for '%s': %s", operator.id, exc)
            return f"Lifting Error: {exc}"

        return raw_result_str

    def _apply_epistemic_effects(self, operator_output: OperatorOutput, operator: OperatorSpec) -> None:
        created_in_batch: Dict[str, str] = {}
        for effect in operator_output.epistemic.effects:
            try:
                if effect.action == "create":
                    uri = self.workbench_api.create_concept(effect.concept_type, effect.local_id, effect.attributes)
                    created_in_batch[effect.local_id] = uri
                elif effect.action == "link":
                    self.workbench_api.link_concepts(
                        self.workbench_api.resolve_local_ref(effect.source_ref, created_in_batch),
                        effect.predicate,
                        self.workbench_api.resolve_local_ref(effect.target_ref, created_in_batch),
                    )
                elif effect.action == "transition":
                    self.workbench_api.transition_concept(
                        self.workbench_api.resolve_local_ref(effect.concept_ref, created_in_batch),
                        effect.new_status,
                        effect.metadata,
                    )
            except Exception as exc:
                logger.warning("Epistemic effect failed for operator '%s': %s", operator.id, exc)

        self.workbench_api.clear_invariant_violations()
        violations = self.invariant_checker.check_all(self.belief_base)
        for violation in violations:
            self.workbench_api.record_invariant_violation(
                violation.concept_uri,
                violation.rule,
                violation.detail,
            )

    def _write_all_control_facts(
        self,
        operator: OperatorSpec,
        run_id: str,
        override_value: Optional[Any] = None,
    ) -> None:
        effects = list(operator.control_effects)
        if operator.control_effect and operator.control_effect not in effects:
            effects.append(operator.control_effect)

        if not effects:
            return

        for effect in effects:
            value = override_value if override_value is not None else effect.value
            if isinstance(value, str):
                value = value.replace("{run_id}", run_id)

            try:
                self.workbench_api.write_control_fact(
                    predicate=effect.predicate,
                    value=value,
                    scope=effect.scope,
                )
            except Exception as exc:
                logger.warning(
                    "Control fact write failed for operator '%s': %s",
                    operator.id,
                    exc,
                )

    def _mark_tool_failed(self) -> None:
        try:
            self.workbench_api.write_control_fact(predicate="ex:toolFailed", value=True)
        except Exception:
            pass

    def _append_execution_step(self, operator_id: str) -> None:
        try:
            self.workbench_api.append_execution_step(operator_id)
        except Exception as exc:
            logger.warning(
                "Execution step write failed for operator '%s': %s",
                operator_id,
                exc,
            )

    def _clear_tool_failed(self) -> None:
        try:
            self.workbench_api.clear_control_fact(predicate="ex:toolFailed")
        except Exception:
            pass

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
            "validation error:",
            "lifting error:",
            "extraction error:",
        )
        return lowered.startswith(error_prefixes)

    def _replace_session_link_if_needed(self, operator: OperatorSpec, merge_target: str) -> None:
        template = operator.output_template
        if not template.replace_session_link_existing or not template.session_link_predicate:
            return
        session_uri = self.belief_base.get_session_uri()
        pred_uri = self._resolve_predicate_uri(template.session_link_predicate)
        self.belief_base.update(
            f"DELETE WHERE {{ <{session_uri}> <{pred_uri}> ?old . }}",
            target=merge_target,
        )

    def _resolve_predicate_uri(self, predicate: str) -> str:
        if predicate.startswith("http://") or predicate.startswith("https://"):
            return predicate
        if ":" in predicate:
            prefix, local = predicate.split(":", 1)
            if prefix == "ex":
                return str(EX[local])
            if prefix == "fin":
                return str(FIN[local])
        return str(EX[predicate])

    def _has_meaningful_output(self, canonical_data: Any) -> bool:
        if canonical_data is None:
            return False
        if isinstance(canonical_data, str):
            return bool(canonical_data.strip())
        if isinstance(canonical_data, dict):
            return any(v is not None and (not isinstance(v, str) or v.strip()) for v in canonical_data.values())
        if isinstance(canonical_data, list):
            return len(canonical_data) > 0
        return True

    # ------------------------------------------------------------------
    # Argument binding (Pillar 3  Deterministic Binding Strategies)
    # ------------------------------------------------------------------

    def _bind_arguments(
        self,
        query: str,
        inputs: List[InputBinding],
        preferred_target: str = "union",
    ) -> Dict[str, Any]:
        """Executes the SPARQL argument query and applies binding strategies.

        Strategies
        ----------
        FIRST     take the first value found; skip if none (optional arg).
        ALL / COLLECT  collect all values into a list.
        UNIQUE    assert exactly one distinct value; raise on 0 or >1.
        COALESCE  take the first value if available; skip otherwise.
        """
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
                logger.warning(
                    "Unknown strategy '%s' for '%s', defaulting to FIRST.", strategy, arg_name
                )
                if values:
                    bound_args[arg_name] = values[0]

        return bound_args
