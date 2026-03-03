from __future__ import annotations

import asyncio
import logging
from typing import Any, AsyncIterator, Dict, List, Tuple

from rdflib import Graph, Literal, RDF

from app.agent.common.executor import ToolExecutor
from app.agent.common.memory.belief import BeliefBase
from app.agent.common.memory.state import Action, AgentState, StepResult
from app.agent.common.memory.retriever import SemanticRetriever
from app.agent.symbolic.ontology_ops.namespaces import EX, FIN, USER
from app.agent.symbolic.knowledge_model import GOAL_SPECS, GoalActivation, resolve_artifact_spec
from app.agent.symbolic.planning import FallbackPolicy, HeuristicPolicy, LLMPolicy
from app.agent.symbolic.ontology_ops.semantic_exec import SemanticExecutor
from app.agent.symbolic.ontology_ops.semantic_extractor import SemanticExtractor
from app.agent.symbolic.planning.planner import SymbolicPlanner
from app.agent.symbolic.workbench import WorkbenchAPI, WorkbenchSnapshotBuilder
from app.schemas.events import AnswerFinal, ErrorEvent, StatusUpdate, ToolEnd, ToolStart
from app.tools.neural.context import ToolContext

logger = logging.getLogger(__name__)

try:
    from app.llm_client.llm_client import LLMClient

    _HAS_LLM_CLIENT = True
except ImportError:
    _HAS_LLM_CLIENT = False
    logger.warning("LLMClient not available - SemanticExtractor will be disabled.")


class SymbolicEngine:
    """Orchestrates Grounding -> Plan -> Execute -> Loop."""

    def __init__(self, retriever: SemanticRetriever, tool_executor: ToolExecutor, max_steps: int = 10):
        self.retriever = retriever
        self.tool_executor = tool_executor
        self.max_steps = max_steps

    async def astream_loop(self, state: AgentState, recorder: Any = None) -> AsyncIterator[str]:
        # 1. Session and Belief Base Initialization
        session_id = state.session_id or "default"
        steps = 0

        belief_base = BeliefBase(session_id=session_id)
        wb_api = WorkbenchAPI(belief_base)

        # 2. Context Setup for Tools and Retriever
        if getattr(self.tool_executor, "ctx", None) is not None:
            self.tool_executor.ctx = ToolContext(
                belief_base=belief_base,
                llm_client=self.tool_executor.ctx.llm_client,
            )
        if hasattr(self.retriever, "belief_base"):
            self.retriever.belief_base = belief_base

        # 3. Memory Cleanup
        belief_base.update(
            "PREFIX ex: <http://fin-agent.org/memory/> DELETE WHERE { ?s ex:latestThesisRun ?o }",
            target="world",
        )
        belief_base.update(
            "PREFIX ex: <http://fin-agent.org/memory/> DELETE WHERE { ?s ex:hasAnswer ?o }",
            target="world",
        )
        wb_api.clear_all_content_from_workbench()

        # 4. Planning Policy Setup (Heuristic/LLM)
        heuristic_policy = HeuristicPolicy()
        planning_policy = heuristic_policy
        llm_client = None
        if _HAS_LLM_CLIENT:
            try:
                llm_client = LLMClient(provider="openai", model="gpt-4o-mini", temperature=0)
                planning_policy = FallbackPolicy(LLMPolicy(llm_client=llm_client), heuristic_policy)
            except Exception as exc:
                logger.warning("Could not create planning LLM policy, using heuristic only: %s", exc)

        planner = SymbolicPlanner(belief_base, policy=planning_policy)

        # 5. Semantic Extractor Initialization
        extractor = None
        if llm_client is not None:
            try:
                extractor = SemanticExtractor(llm_client=llm_client)
            except Exception as exc:
                logger.warning("Could not create SemanticExtractor: %s", exc)

        semantic_executor = SemanticExecutor(self.tool_executor, belief_base, extractor=extractor)

        # 6. Workbench Preparation
        wb_builder = WorkbenchSnapshotBuilder(belief_base)
        wb_api.ensure_context()

        yield StatusUpdate(status="Simbolic Engine Started...", step=0).to_event().to_sse()

        # 7. User Input Processing
        if state.input:
            wb_api.set_latest_user_message(state.input)

        # 8. Goal Activation (Retrieval or Fallback)
        activation = await asyncio.to_thread(
            self.retriever.activate_goal_from_input,
            state.input,
            recorder,
        )
        if not activation:
            activation = GoalActivation(
                goal_id="AnswerUser",
                user_summary=(state.input or "")[:200],
                confidence=0.5,
            )
        resolved_artifact = resolve_artifact_spec(activation.goal_id, activation.artifact_type)
        activation.artifact_type = resolved_artifact.id

        # 9. Update Goals in Workbench
        wb_api.set_goal_activation(activation)
        goals_to_activate = self._expand_goal_activation(
            activation.goal_id,
            {
                **(activation.params or {}),
                **(
                    {"ambiguity_reason": activation.ambiguity_reason}
                    if activation.ambiguity_reason
                    else {}
                ),
            },
            activation.artifact_type,
            activation.ambiguous,
            activation.confidence,
        )
        wb_api.replace_active_goals(goals_to_activate)
        state.intent = activation.model_dump()

        # 10. Financial Grounding (Risk Profile)
        should_ground_finance = self._should_run_financial_grounding(activation.goal_id, activation.params)
        has_profile = belief_base.ask(
            """
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK { ?s a ex:Session ; ex:hasProfile ?p }
            """
        )
        if should_ground_finance and not has_profile:
            yield StatusUpdate(status="Grounding: Extrayendo perfil de riesgo...", step=0).to_event().to_sse()
            self._merge_profile_from_intent(belief_base, activation.params)

        # 11. Initial Snapshot
        try:
            snapshot = wb_builder.build()
            state.workbench_snapshot = snapshot.model_dump()
        except Exception as exc:
            logger.error("Failed to build initial workbench snapshot: %s", exc)

        # 12. Main Loop: Plan -> Execute -> Repeat
        while steps < self.max_steps:
            steps += 1
            yield StatusUpdate(status=f"Planificando paso {steps}...", step=steps).to_event().to_sse()

            # a. Planning
            execution_history = self._build_execution_history(state)
            plan_result = await planner.aplan(
                workbench_snapshot=state.workbench_snapshot,
                execution_history=execution_history,
            )

            selected_op_id = plan_result.selected_operator.id if plan_result.selected_operator else "None"
            valid_ops_ids = [op.id for op in plan_result.valid_operators]
            logger.info("Symbolic Plan: %s - Selected: %s - Candidates: %s", plan_result.kind, selected_op_id, valid_ops_ids)

            if recorder:
                recorder.log_event(
                    "planning_decision",
                    "SymbolicPlanner",
                    {
                        "kind": plan_result.kind,
                        "policy_name": plan_result.policy_name,
                        "decision": plan_result.decision,
                        "fallback_used": plan_result.fallback_used,
                        "candidate_ops": valid_ops_ids,
                        "target_goal_id": plan_result.target_goal_id,
                        "selected_operator": selected_op_id,
                        "valid_operators": valid_ops_ids,
                        "reasoning": plan_result.why,
                    },
                )

            # b. Handle Plan Results
            if plan_result.kind == "finish":
                yield AnswerFinal(answer=plan_result.answer).to_event().to_sse()
                state.ledger.append(
                    StepResult(
                        action=Action(tool_name="finish", tool_args={}),
                        result=plan_result.answer,
                        rationale="Symbolic goals met",
                    )
                )
                return

            if plan_result.kind == "ask_user":
                answer = plan_result.answer or "Necesito mas contexto para continuar."
                yield AnswerFinal(answer=answer).to_event().to_sse()
                state.ledger.append(
                    StepResult(
                        action=Action(tool_name="ask_user", tool_args={}),
                        result=answer,
                        rationale=plan_result.why,
                    )
                )
                return

            if plan_result.kind == "fail":
                error_msg = f"Cannot proceed: {plan_result.answer}"
                yield ErrorEvent(error=error_msg).to_event().to_sse()
                return

            if plan_result.kind == "action" and plan_result.selected_operator:
                # c. Operator Execution
                op = plan_result.selected_operator
                yield StatusUpdate(status=f"Ejecutando operador: {op.description}", step=steps).to_event().to_sse()
                tool_id = f"tool_{steps}"
                yield ToolStart(tool_id=tool_id, tool_name=op.tool_name, tool_args={}).to_event().to_sse()

                try:
                    result_text = await semantic_executor.execute_operator(op)
                    yield ToolEnd(tool_id=tool_id, tool_name=op.tool_name, result=result_text[:200]).to_event().to_sse()

                    state.ledger.append(
                        StepResult(
                            action=Action(tool_name=op.tool_name, tool_args={"operator": op.id}),
                            result=result_text,
                            rationale=f"Executed {op.id}",
                        )
                    )
                except Exception as exc:
                    logger.error("Semantic execution error: %s", exc)
                    yield ErrorEvent(error=str(exc)).to_event().to_sse()
                    return

                # d. Snapshot Update after Execution
                try:
                    snapshot = wb_builder.build()
                    state.workbench_snapshot = snapshot.model_dump()
                except Exception as exc:
                    logger.error("Failed to update workbench snapshot: %s", exc)
            else:
                yield ErrorEvent(error="Unknown planner state").to_event().to_sse()
                return

        yield ErrorEvent(error="Max steps reached in Symbolic Engine").to_event().to_sse()

    def _expand_goal_activation(
        self,
        goal_id: str,
        params: Dict[str, Any],
        artifact_type: str | None,
        ambiguous: bool,
        confidence: float,
    ) -> List[Tuple[str, float, Dict[str, Any]]]:
        enriched_params: Dict[str, Any] = dict(params or {})
        if artifact_type:
            enriched_params["artifact_type"] = artifact_type
        enriched_params["ambiguous"] = bool(ambiguous)
        enriched_params["confidence"] = float(confidence)

        goals: List[Tuple[str, float, Dict[str, Any]]] = [(goal_id, 1.0, enriched_params)]
        spec = GOAL_SPECS.get(goal_id)
        if not spec:
            return goals

        for idx, subgoal_id in enumerate(spec.subgoals):
            priority = max(0.1, 0.9 - (idx * 0.1))
            goals.append((subgoal_id, priority, dict(enriched_params)))
        return goals

    def _build_execution_history(self, state: AgentState) -> List[str]:
        history: List[str] = []
        for step in state.ledger:
            operator_id = (step.action.tool_args or {}).get("operator")
            if operator_id:
                history.append(str(operator_id))
            elif step.action.tool_name:
                history.append(str(step.action.tool_name))
        return history

    def _should_run_financial_grounding(self, goal_id: str, activation_params: Dict[str, Any]) -> bool:
        if goal_id in {"ThesisGenerated", "UpdateProfile", "ProfileReady", "StrategyReady", "UniverseReady", "EnrichmentReady"}:
            return True
        return bool((activation_params or {}).get("risk_level") or (activation_params or {}).get("sectors"))

    def _merge_profile_from_intent(self, belief_base: BeliefBase, activation_params: Dict[str, Any]) -> None:
        g = Graph()
        g.bind("ex", EX)
        g.bind("fin", FIN)
        g.bind("user", USER)

        session_uri = belief_base.get_session_uri()
        run_id = "grounding"
        pr = EX[f"ProfileRun_{run_id}"]
        prof = EX[f"InvestorProfile_{run_id}"]

        g.add((pr, RDF.type, EX.ProfileRun))
        g.add((prof, RDF.type, FIN.InvestorProfile))
        g.add((session_uri, EX.latestProfileRun, pr))
        g.add((pr, EX.producedProfile, prof))
        g.add((session_uri, EX.hasProfile, prof))

        risk = activation_params.get("risk_level")
        if risk:
            g.add((prof, FIN.riskLevel, Literal(risk)))

        for sector in activation_params.get("sectors", []) or []:
            g.add((prof, EX.preferredSector, Literal(sector)))

        belief_base.merge_graph(g)
        WorkbenchAPI(belief_base).write_control_fact("ex:profileReady", True)
        logger.info("Grounding complete (merged profile graph).")
