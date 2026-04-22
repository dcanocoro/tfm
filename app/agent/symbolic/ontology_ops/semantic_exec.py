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

    async def execute_operator(self, operator: OperatorSpec) -> str:
        """Runs the active Bind -> Execute -> Apply -> Append pipeline."""
        logger.info("Binding arguments for operator '%s'...", operator.id)
        try:
            tool_args = self._bind_arguments(
                operator.argument_query,
                operator.inputs,
                preferred_target=operator.argument_query_target,
            )
            logger.info("Bound args: %s", tool_args)
        except Exception as exc:
            logger.error("Binding failed for '%s': %s", operator.id, exc)
            return f"Binding Error: {exc}"

        action = Action(tool_name=operator.tool_name, tool_args=tool_args)
        try:
            raw_result_str = await self.tool_executor.aexecute(action)
        except Exception as exc:
            logger.error("Tool execution failed for '%s': %s", operator.tool_name, exc)
            return f"Tool Error: {exc}"

        if self._is_tool_error_result(raw_result_str):
            logger.error("Tool returned error-like payload for '%s': %s", operator.tool_name, raw_result_str)
            return f"Tool Error: {raw_result_str}"

        if operator.output_contract not in {"epistemic", "epistemic+narrative"}:
            return (
                f"Unsupported Output Contract: operator '{operator.id}' uses "
                f"'{operator.output_contract}', but only epistemic contracts are supported."
            )

        try:
            operator_output = OperatorOutput.model_validate_json(raw_result_str)
            self._apply_epistemic_effects(operator_output, operator)
            self._append_execution_step(operator.id)
        except Exception as exc:
            logger.error("Semantic effect application failed for '%s': %s", operator.id, exc)
            return f"Lifting Error: {exc}"

        return raw_result_str

    def _apply_epistemic_effects(self, operator_output: OperatorOutput, operator: OperatorSpec) -> None:
        created_in_batch: Dict[str, str] = {}
        for effect in operator_output.epistemic.effects:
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
                concept_uri = self.workbench_api.resolve_local_ref(effect.concept_ref, created_in_batch)
                self.workbench_api.transition_concept(concept_uri, effect.new_status, effect.metadata)
                if bool((effect.metadata or {}).get("cascade_retraction")):
                    self.workbench_api.cascade_retraction(concept_uri)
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
