"""
semantic_exec.py â€” Semantic Executor
=====================================
Orchestrates the Bind â†’ Execute â†’ Extract â†’ Validate â†’ Lift â†’ Merge pipeline.

Pipeline v2
-----------
1. **Bind**      â€“ SPARQL argument query + binding strategies.
2. **Execute**   â€“ call the registered tool via ToolExecutor.
3. **Normalize** â€“ convert raw tool output to canonical Python objects.
4. **Extract**   â€“ (NEW) if extraction_mode != "none", convert text to
                   structured JSON via SemanticExtractor.
5. **Validate**  â€“ (NEW) check required_fields + min_confidence.
6. **Lift**      â€“ map canonical data to RDF Graph (GraphTemplate).
7. **Merge**     â€“ commit to world or workbench depending on validation.
"""

import logging
import uuid
from typing import Any, Dict, List, Optional

from app.agent.common.memory.belief import BeliefBase
from app.agent.common.executor import ToolExecutor
from app.agent.common.memory.state import Action
from app.agent.symbolic.knowledge_model import InputBinding, OperatorSpec
from app.agent.symbolic.semantic_lifter import SemanticLifter
from app.agent.symbolic.semantic_extractor import SemanticExtractor
from app.agent.symbolic.validation import validate_canonical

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
    """
    Component 2.2: The Semantic Executor.

    Pipeline per operator (v2)
    --------------------------
    1. **Bind**      â€“ execute the SPARQL argument query and apply binding
                       strategies (FIRST / ALL / UNIQUE / COALESCE).
    2. **Execute**   â€“ call the registered tool via ToolExecutor.
    3. **Normalize** â€“ convert raw tool output to canonical Python objects
                       (via SemanticLifter.normalize).
    4. **Extract**   â€“ (NEW) if operator.extraction_mode != "none", call
                       SemanticExtractor to produce canonical JSON.
    5. **Validate**  â€“ (NEW) check required_fields + min_confidence via
                       validate_canonical().
    6. **Lift**      â€“ map canonical data to an RDF Graph
                       (via SemanticLifter.lift, guided by GraphTemplate).
    7. **Merge**     â€“ if validation passed: merge to operator.merge_policy
                       target.  If failed: merge to workbench (if staging_on_fail)
                       or skip entirely.
    """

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

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def execute_operator(self, operator: OperatorSpec) -> str:
        """Runs the full Bind â†’ Execute â†’ Extract â†’ Validate â†’ Lift â†’ Merge pipeline.

        Returns the raw tool output string (for logging / ledger recording).
        Returns an error/info string prefixed with the failure phase on any issue.
        """
        run_id = str(uuid.uuid4())[:8]

        # Step 1 â€” Bind
        logger.info("Binding arguments for operator '%s'...", operator.id)
        try:
            tool_args = self._bind_arguments(operator.argument_query, operator.inputs)
            logger.info("Bound args: %s", tool_args)
        except Exception as exc:
            logger.error("Binding failed for '%s': %s", operator.id, exc)
            return f"Binding Error: {exc}"

        # Step 2 â€” Execute
        action = Action(tool_name=operator.tool_name, tool_args=tool_args)
        try:
            raw_result_str = await self.tool_executor.aexecute(action)
        except Exception as exc:
            logger.error("Tool execution failed for '%s': %s", operator.tool_name, exc)
            return f"Tool Error: {exc}"

        # Steps 3â€“7 â€” Normalize â†’ Extract â†’ Validate â†’ Lift â†’ Merge
        try:
            # Step 3 â€” Normalize
            canonical_data = self.lifter.normalize(raw_result_str)

            # Step 4 â€” Extract (if needed)
            if operator.extraction_mode != "none" and self.extractor is not None:
                extracted = await self.extractor.extract(raw_result_str, operator)
                if extracted is None:
                    # Extraction failed completely
                    if operator.staging_on_fail:
                        logger.warning(
                            "Extraction failed for '%s' â€” lifting raw data to workbench.",
                            operator.id,
                        )
                        output_graph = self.lifter.lift(
                            canonical_data, operator.output_template, run_id,
                            extraction_mode=operator.extraction_mode,
                        )
                        self.belief_base.merge_graph(output_graph, target="workbench")
                        return (
                            f"Extraction failed for '{operator.id}'. "
                            f"Raw data ({len(output_graph)} triples) sent to workbench."
                        )
                    return f"Extraction Error: extractor returned None for '{operator.id}'"
                canonical_data = extracted

            # Step 5 â€” Validate
            validation = validate_canonical(canonical_data, operator.output_template)

            if validation.ok:
                # Step 6+7 â€” Lift â†’ Merge to target graph
                merge_target = _resolve_merge_target(operator.merge_policy)
                output_graph = self.lifter.lift(
                    canonical_data, operator.output_template, run_id,
                    extraction_mode=operator.extraction_mode,
                )
                self.belief_base.merge_graph(output_graph, target=merge_target)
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
                        "Operator '%s': validation failed â€” %d triples sent to workbench. Errors: %s",
                        operator.id, len(output_graph), errors_str,
                    )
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
            logger.error("Semantic lifting failed for '%s': %s", operator.id, exc)
            return f"Lifting Error: {exc}"

        return raw_result_str

    # ------------------------------------------------------------------
    # Argument binding (Pillar 3 â€” Deterministic Binding Strategies)
    # ------------------------------------------------------------------

    def _bind_arguments(self, query: str, inputs: List[InputBinding]) -> Dict[str, Any]:
        """Executes the SPARQL argument query and applies binding strategies.

        Strategies
        ----------
        FIRST    â€“ take the first value found; skip if none (optional arg).
        ALL / COLLECT â€“ collect all values into a list.
        UNIQUE   â€“ assert exactly one distinct value; raise on 0 or >1.
        COALESCE â€“ take the first value if available; skip otherwise.
        """
        results = self.belief_base.select(query)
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
