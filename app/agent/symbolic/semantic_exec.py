"""
semantic_exec.py — Semantic Executor
=====================================
Orchestrates the Bind → Execute → Lift → Merge pipeline for each operator.

The lifting step is fully delegated to ``SemanticLifter``, keeping this module
focused on I/O orchestration and argument binding.
"""

import logging
import uuid
from typing import Any, Dict, List

from app.agent.common.memory.belief import BeliefBase
from app.agent.common.executor import ToolExecutor
from app.agent.common.memory.state import Action
from app.agent.symbolic.ontology import InputBinding, OperatorSpec
from app.agent.symbolic.semantic_lifter import SemanticLifter

logger = logging.getLogger(__name__)


class SemanticExecutor:
    """
    Component 2.2: The Semantic Executor.

    Pipeline per operator
    ---------------------
    1. **Bind**      – execute the SPARQL argument query and apply binding
                       strategies (FIRST / ALL / UNIQUE / COALESCE).
    2. **Execute**   – call the registered tool via ToolExecutor.
    3. **Normalize** – convert raw tool output to canonical Python objects
                       (via SemanticLifter.normalize).
    4. **Lift**      – map canonical data to an RDF Graph
                       (via SemanticLifter.lift, guided by GraphTemplate).
    5. **Merge**     – commit the produced graph into the BeliefBase world graph.

    The Semantic Lifting logic (steps 3–4) is entirely encapsulated in
    ``SemanticLifter`` and is driven by the declarative ``GraphTemplate``
    attached to each ``OperatorSpec``.
    """

    def __init__(self, tool_executor: ToolExecutor, belief_base: BeliefBase) -> None:
        self.tool_executor = tool_executor
        self.belief_base = belief_base
        self.lifter = SemanticLifter(belief_base)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def execute_operator(self, operator: OperatorSpec) -> str:
        """Runs the full Bind → Execute → Lift → Merge pipeline.

        Returns the raw tool output string (for logging / ledger recording).
        Returns an error string prefixed with the failure phase on any exception.
        """
        run_id = str(uuid.uuid4())[:8]

        # Step 1 — Bind
        logger.info("Binding arguments for operator '%s'...", operator.id)
        try:
            tool_args = self._bind_arguments(operator.argument_query, operator.inputs)
            logger.info("Bound args: %s", tool_args)
        except Exception as exc:
            logger.error("Binding failed for '%s': %s", operator.id, exc)
            return f"Binding Error: {exc}"

        # Step 2 — Execute
        action = Action(tool_name=operator.tool_name, tool_args=tool_args)
        try:
            raw_result_str = await self.tool_executor.aexecute(action)
        except Exception as exc:
            logger.error("Tool execution failed for '%s': %s", operator.tool_name, exc)
            return f"Tool Error: {exc}"

        # Steps 3–5 — Normalize → Lift → Merge
        try:
            canonical_data = self.lifter.normalize(raw_result_str)
            output_graph = self.lifter.lift(canonical_data, operator.output_template, run_id)
            self.belief_base.merge_graph(output_graph, target="world")
            logger.info(
                "Operator '%s' produced %d triples merged into world graph.",
                operator.id, len(output_graph),
            )
        except Exception as exc:
            logger.error("Semantic lifting failed for '%s': %s", operator.id, exc)
            return f"Lifting Error: {exc}"

        return raw_result_str

    # ------------------------------------------------------------------
    # Argument binding (Pillar 3 — Deterministic Binding Strategies)
    # ------------------------------------------------------------------

    def _bind_arguments(self, query: str, inputs: List[InputBinding]) -> Dict[str, Any]:
        """Executes the SPARQL argument query and applies binding strategies.

        Strategies
        ----------
        FIRST    – take the first value found; skip if none (optional arg).
        ALL / COLLECT – collect all values into a list.
        UNIQUE   – assert exactly one distinct value; raise on 0 or >1.
        COALESCE – take the first value if available; skip otherwise.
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
