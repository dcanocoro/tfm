from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, AsyncIterator, Optional

from app.agent.common.executor import ToolExecutor
from app.agent.common.memory.belief import BeliefBase
from app.agent.common.memory.retriever import SemanticRetriever
from app.agent.symbolic.knowledge_model import DELIBERATIVE_OPERATORS
from app.agent.symbolic.ontology_ops.semantic_exec import SemanticExecutor
from app.agent.symbolic.planning import HeuristicPolicy
from app.agent.symbolic.planning.planner import SymbolicPlanner
from app.agent.symbolic.workbench.api import WorkbenchAPI
from app.agent.symbolic.workbench.snapshot import WorkbenchSnapshotBuilder
from app.schemas.events import AnswerFinal, ErrorEvent, StatusUpdate, ToolEnd, ToolStart
from app.tools.neural.context import ToolContext

logger = logging.getLogger(__name__)


class SymbolicEngine:
    """Orchestrates Grounding -> Plan -> Execute -> Loop."""

    def __init__(self, retriever: SemanticRetriever, tool_executor: ToolExecutor, max_steps: int = 15):
        self.retriever = retriever
        self.tool_executor = tool_executor
        self.max_steps = max_steps
        self.last_answer: Optional[str] = None
        self.last_terminal_kind: Optional[str] = None

    async def astream_loop(
        self,
        user_input: str,
        session_id: Optional[str] = None,
        recorder: Any = None,
    ) -> AsyncIterator[str]:
    
        # 1. Session and Belief Base Initialization
        session_id = session_id or "default"
        steps = 0
        self.last_answer = None
        self.last_terminal_kind = None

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
            "PREFIX ex: <http://fin-agent.org/memory/> DELETE WHERE { ?s ex:hasAnswer ?o }",
            target="world",
        )
        wb_api.clear_all_content_from_workbench()
        wb_api.clear_epistemic_session_content()

        # 4. Planning Policy Setup
        planner = SymbolicPlanner(belief_base, policy=HeuristicPolicy(), operators=DELIBERATIVE_OPERATORS)
        semantic_executor = SemanticExecutor(self.tool_executor, belief_base)

        # 6. Workbench Preparation
        wb_builder = WorkbenchSnapshotBuilder(belief_base)
        wb_api.ensure_context()
        previous_snapshot = None

        self._log_story(
            recorder,
            "research_started",
            step=0,
            phase="Init",
            summary=f"Inicio de sesión de research '{session_id}'.",
        )

        yield StatusUpdate(status="[Init] Sesión de research iniciada.", step=0).to_event().to_sse()

        # 7. User Input Processing
        if user_input:
            wb_api.set_latest_user_message(user_input)
        self._log_story(
            recorder,
            "context_initialized",
            step=0,
            phase="Init",
            summary="Contexto deliberativo inicializado y mensaje del usuario registrado.",
            artifacts={"user_input": (user_input or "")[:300]},
        )

        # 10. Initial Snapshot
        try:
            previous_snapshot = wb_builder.build()
        except Exception as exc:
            logger.error("Failed to build initial workbench snapshot: %s", exc)

        # 11. Main Loop: Plan -> Execute -> Repeat
        while steps < self.max_steps:
            steps += 1
            yield StatusUpdate(status=f"[Plan] Evaluando paso {steps}.", step=steps).to_event().to_sse()

            # a. Planning
            execution_history = wb_api.read_execution_history()
            logger.info(
                "Planning context session=%s step=%d history_len=%d history_tail=%s",
                session_id,
                steps,
                len(execution_history),
                execution_history[-8:],
            )
            plan_result = await planner.aplan()
            state_summary = plan_result.state_summary or {}

            selected_op_id = plan_result.selected_operator.id if plan_result.selected_operator else "None"
            valid_ops_ids = [op.id for op in plan_result.valid_operators]
            focus_target = None
            if plan_result.selected_operator is not None:
                try:
                    focus_target = semantic_executor.preview_binding(plan_result.selected_operator).get("focus_target")
                except Exception:
                    focus_target = None
            plan_result.focus_target = focus_target
            logger.info(
                "Symbolic Plan: %s - Selected: %s - Candidates: %s - Why: %s - Failing: %s",
                plan_result.kind,
                selected_op_id,
                valid_ops_ids,
                plan_result.why,
                state_summary.get("failing_condition"),
            )
            self._log_story(
                recorder,
                "planner_step",
                step=steps,
                phase="Plan",
                operator_id=selected_op_id if selected_op_id != "None" else None,
                reason=plan_result.why,
                summary=self._planner_narrative(steps, plan_result, state_summary, focus_target),
                counts=state_summary,
                artifacts={"focus_target": focus_target, "candidate_targets": valid_ops_ids},
            )

            if recorder:
                recorder.log_event(
                    "operator_selected",
                    "SymbolicPlanner",
                    {
                        "step": steps,
                        "phase": self._phase_name(plan_result.selected_operator.id if plan_result.selected_operator else None),
                        "operator_id": plan_result.selected_operator.id if plan_result.selected_operator else None,
                        "reason": plan_result.why,
                        "summary": self._planner_narrative(steps, plan_result, state_summary, focus_target),
                        "counts": state_summary,
                        "artifacts": {"candidate_ops": valid_ops_ids, "kind": plan_result.kind, "focus_target": focus_target},
                    },
                )

            # b. Handle Plan Results
            if plan_result.kind == "fail":
                error_msg = plan_result.answer or "no candidates"
                self.last_terminal_kind = "fail"
                self._log_story(
                    recorder,
                    "research_failed",
                    step=steps,
                    phase="Plan",
                    reason=plan_result.why,
                    summary=error_msg,
                )
                yield ErrorEvent(error=error_msg).to_event().to_sse()
                return

            if plan_result.kind == "action" and plan_result.selected_operator:
                # c. Operator Execution
                op = plan_result.selected_operator
                phase = self._phase_name(op.id)
                start_message = self._planner_narrative(steps, plan_result, state_summary, focus_target)
                start_detail = self._render_focus_target(focus_target)
                yield StatusUpdate(status=self._compose_status(phase, start_message, start_detail), step=steps).to_event().to_sse()
                tool_id = f"tool_{steps}"
                yield ToolStart(tool_id=tool_id, tool_name=op.tool_name, tool_args={}).to_event().to_sse()
                self._log_story(
                    recorder,
                    "operator_started",
                    step=steps,
                    phase=phase,
                    operator_id=op.id,
                    tool_name=op.tool_name,
                    reason=plan_result.why,
                    summary=start_message,
                    artifacts={"candidate_ops": valid_ops_ids, "focus_target": focus_target},
                )

                try:
                    execution_started = time.perf_counter()
                    result_text = await semantic_executor.execute_operator(op)
                    exec_summary = dict(getattr(semantic_executor, "last_execution_summary", {}) or {})
                    exec_summary["timing_ms"] = exec_summary.get("timing_ms") or round((time.perf_counter() - execution_started) * 1000, 2)
                    if self._is_semantic_error_result(result_text):
                        error_msg = (
                            f"Semantic execution returned error-like result for operator '{op.id}': "
                            f"{result_text}"
                        )
                        logger.error(error_msg)
                        self.last_terminal_kind = "fail"
                        self._log_story(
                            recorder,
                            "research_failed",
                            step=steps,
                            phase=phase,
                            operator_id=op.id,
                            tool_name=op.tool_name,
                            reason=plan_result.why,
                            summary=error_msg,
                            timing_ms=exec_summary.get("timing_ms"),
                        )
                        yield ErrorEvent(error=error_msg).to_event().to_sse()
                        return
                    yield ToolEnd(
                        tool_id=tool_id,
                        tool_name=op.tool_name,
                        result=str(exec_summary.get("narrative") or result_text)[:200],
                    ).to_event().to_sse()
                    current_snapshot = previous_snapshot
                    snapshot_summary = {}
                    try:
                        current_snapshot = wb_builder.build()
                        snapshot_summary = wb_builder.summarize(current_snapshot, previous_snapshot)
                    except Exception as exc:
                        logger.error("Failed to update workbench snapshot: %s", exc)
                    self._log_story(
                        recorder,
                        "operator_finished",
                        step=steps,
                        phase=phase,
                        operator_id=op.id,
                        tool_name=op.tool_name,
                        reason=plan_result.why,
                        summary=self._operator_finished_summary(op.id, exec_summary, snapshot_summary),
                        counts=(exec_summary.get("epistemic_delta") or {}).get("counts") or snapshot_summary.get("counts"),
                        timing_ms=exec_summary.get("timing_ms"),
                        artifacts={
                            "binding_summary": exec_summary.get("binding_summary"),
                            "tool_summary": exec_summary.get("tool_summary"),
                            "validation_summary": exec_summary.get("validation_summary"),
                            "state_summary": snapshot_summary,
                            "focus_target": focus_target,
                            "created_items": (exec_summary.get("epistemic_delta") or {}).get("created"),
                            "status_changes": (exec_summary.get("epistemic_delta") or {}).get("transitioned"),
                            "evidence_items": ((exec_summary.get("tool_summary") or {}).get("evidence_items") or []),
                            "diagnostics": exec_summary.get("diagnostics") or [],
                            "llm_prompt": (exec_summary.get("tool_summary") or {}).get("llm_prompt"),
                            "llm_response": (exec_summary.get("tool_summary") or {}).get("llm_response"),
                            "answer_preview": (exec_summary.get("tool_summary") or {}).get("answer_preview"),
                            "answer_full": (exec_summary.get("tool_summary") or {}).get("answer_full"),
                        },
                        epistemic_delta=exec_summary.get("epistemic_delta"),
                        invariants=exec_summary.get("invariant_summary", {}).get("violations"),
                    )
                    status_detail = self._operator_secondary_line(exec_summary, snapshot_summary)
                    yield StatusUpdate(
                        status=self._compose_status(phase, self._operator_finished_summary(op.id, exec_summary, snapshot_summary), status_detail),
                        step=steps,
                    ).to_event().to_sse()
                    if op.id == "Frame":
                        self._log_story(
                            recorder,
                            "question_framed",
                            step=steps,
                            phase=phase,
                            operator_id=op.id,
                            summary=exec_summary.get("narrative") or "La pregunta quedó enmarcada en subpreguntas, hipótesis y supuestos.",
                            counts=(exec_summary.get("epistemic_delta") or {}).get("counts"),
                            artifacts={"created_items": (exec_summary.get("epistemic_delta") or {}).get("created")},
                            epistemic_delta=exec_summary.get("epistemic_delta"),
                        )
                    if exec_summary.get("epistemic_delta"):
                        self._log_story(
                            recorder,
                            "epistemic_state_changed",
                            step=steps,
                            phase=phase,
                            operator_id=op.id,
                            summary=self._epistemic_summary(snapshot_summary),
                            counts=(exec_summary.get("epistemic_delta") or {}).get("counts"),
                            epistemic_delta=exec_summary.get("epistemic_delta"),
                            artifacts={"status_changes": snapshot_summary.get("changes", {}).get("status_changes", [])},
                        )
                    invariant_summary = exec_summary.get("invariant_summary", {})
                    diagnostics = exec_summary.get("diagnostics") or []
                    if diagnostics:
                        logger.warning("Paso %d [%s]: degradación semántica detectada: %s", steps, phase, diagnostics)
                    if invariant_summary.get("count"):
                        logger.warning(
                            "Paso %d [%s]: detectadas %d violaciones de invariantes.",
                            steps,
                            phase,
                            invariant_summary["count"],
                        )
                        self._log_story(
                            recorder,
                            "invariant_detected",
                            step=steps,
                            phase=phase,
                            operator_id=op.id,
                            summary=f"Se detectaron {invariant_summary['count']} violaciones de invariantes.",
                            invariants=invariant_summary.get("violations"),
                        )
                    if op.id == "CommitAnswer":
                        final_answer = self._fetch_final_answer(belief_base) or result_text
                        self.last_answer = final_answer
                        self.last_terminal_kind = "finish"
                        self._log_story(
                            recorder,
                            "answer_committed",
                            step=steps,
                            phase=phase,
                            operator_id=op.id,
                            tool_name=op.tool_name,
                            summary=exec_summary.get("narrative") or "La respuesta final quedó comprometida en memoria.",
                            artifacts={
                                "answer_preview": ((exec_summary.get("tool_summary") or {}).get("answer_preview") or final_answer[:200]),
                                "answer_full": ((exec_summary.get("tool_summary") or {}).get("answer_full") or final_answer),
                                "focus_target": focus_target,
                            },
                        )
                        self._log_story(
                            recorder,
                            "research_finished",
                            step=steps,
                            phase="Commit",
                            operator_id=op.id,
                            summary="Flujo research finalizado correctamente.",
                        )
                        yield AnswerFinal(answer=final_answer).to_event().to_sse()
                        return
                    previous_snapshot = current_snapshot
                except Exception as exc:
                    logger.error("Semantic execution error: %s", exc)
                    self.last_terminal_kind = "fail"
                    self._log_story(
                        recorder,
                        "research_failed",
                        step=steps,
                        phase=phase,
                        operator_id=op.id,
                        tool_name=op.tool_name,
                        summary=str(exc),
                    )
                    yield ErrorEvent(error=str(exc)).to_event().to_sse()
                    return
            else:
                self._log_story(
                    recorder,
                    "research_failed",
                    step=steps,
                    phase="Plan",
                    summary="Unknown planner state",
                )
                yield ErrorEvent(error="Unknown planner state").to_event().to_sse()
                return

        self.last_terminal_kind = "fail"
        self._log_story(
            recorder,
            "research_failed",
            step=steps,
            phase="Plan",
            summary="Max steps reached in Symbolic Engine",
        )
        yield ErrorEvent(error="Max steps reached in Symbolic Engine").to_event().to_sse()

    def _is_semantic_error_result(self, result_text: Any) -> bool:
        if not isinstance(result_text, str):
            return False
        lowered = result_text.strip().lower()
        error_prefixes = (
            "binding error:",
            "tool error:",
            "lifting error:",
            "validation error:",
            "extraction error:",
            "error executing ",
            "error: tool ",
        )
        return lowered.startswith(error_prefixes)

    def _fetch_final_answer(self, belief_base: BeliefBase) -> Optional[str]:
        query = """
        PREFIX ex: <http://fin-agent.org/memory/>
        PREFIX fin: <http://fin-agent.org/ontology/>
        SELECT ?content WHERE {
          ?s a ex:Session ; ex:hasAnswer ?a .
          ?a a fin:AgentResponse ; fin:answerContent ?content .
        } LIMIT 1
        """
        return belief_base.select_one(query, variable="content", target="world")

    def _phase_name(self, operator_id: Optional[str]) -> str:
        phases = {
            None: "Plan",
            "Frame": "Frame",
            "Probe": "Probe",
            "Synthesize": "Synthesize",
            "Reconsider": "Reconsider",
            "CommitAnswer": "Commit",
        }
        return phases.get(operator_id, "Execute")

    def _planner_narrative(self, step: int, plan_result: Any, state_summary: dict, focus_target: Optional[dict] = None) -> str:
        selected = plan_result.selected_operator.id if plan_result.selected_operator else "ningún operador"
        target = self._render_focus_target(focus_target)
        failing = state_summary.get("failing_condition")
        base = f"Paso {step}: el planner elige {selected} porque {plan_result.why or 'la política lo considera la mejor transición'}."
        if failing:
            base += f" Sigue fallando {failing}."
        if target:
            base += f" Actuará sobre {target}."
        return base

    def _operator_finished_summary(self, operator_id: str, exec_summary: dict, snapshot_summary: dict) -> str:
        narrative = exec_summary.get("narrative") or f"{operator_id} terminó."
        return f"{operator_id}: {narrative}"

    def _epistemic_summary(self, snapshot_summary: dict) -> str:
        changes = (snapshot_summary or {}).get("changes") or {}
        fragments = []
        if changes.get("new_hypotheses"):
            fragments.append(f"hipótesis nuevas: {', '.join(changes['new_hypotheses'])}")
        if changes.get("new_gaps"):
            fragments.append(f"gaps abiertos: {', '.join(changes['new_gaps'])}")
        if changes.get("new_conflicts"):
            fragments.append(f"conflictos activos: {', '.join(changes['new_conflicts'])}")
        if changes.get("resolved_conflicts"):
            fragments.append(f"conflictos resueltos: {', '.join(changes['resolved_conflicts'])}")
        if changes.get("answered_subquestions"):
            fragments.append(f"subpreguntas resueltas: {', '.join(changes['answered_subquestions'])}")
        if changes.get("answer_committed"):
            fragments.append("respuesta final disponible")
        return "; ".join(fragments) if fragments else "El estado epistemológico se actualizó sin cambios narrativos destacados."

    def _log_story(self, recorder: Any, event_type: str, **content: Any) -> None:
        if not recorder:
            return
        recorder.log_event(event_type, "SymbolicEngine", content)

    def _render_focus_target(self, focus_target: Optional[dict]) -> str:
        if not focus_target:
            return ""
        label = focus_target.get("content") or focus_target.get("uri") or ""
        target_type = focus_target.get("type") or ""
        if label and target_type:
            return f"{target_type} '{label}'"
        return str(label)

    def _compose_status(self, phase: str, primary: str, secondary: str = "") -> str:
        if secondary:
            return f"[{phase}] {primary}\n{secondary}"
        return f"[{phase}] {primary}"

    def _operator_secondary_line(self, exec_summary: dict, snapshot_summary: dict) -> str:
        diagnostics = exec_summary.get("diagnostics") or []
        if diagnostics:
            return f"Anomalía: {', '.join(diagnostics)}."
        llm_summary = (exec_summary.get("tool_summary") or {}).get("llm_summary")
        delta = exec_summary.get("epistemic_delta") or {}
        created = [item.get("label") for item in (delta.get("created") or []) if item.get("label")]
        transitioned = [item for item in (delta.get("transitioned") or [])]
        changes = (snapshot_summary or {}).get("changes") or {}
        details = []
        if llm_summary:
            details.append(llm_summary)
        focus = (exec_summary.get("binding_summary") or {}).get("focus_target") or {}
        focus_uri = focus.get("uri")
        focus_transition = next((item for item in transitioned if item.get("uri") == focus_uri), None)
        if focus_transition and ("coverage_delta" in focus_transition or focus_transition.get("from") != focus_transition.get("to")):
            coverage = focus_transition.get("coverage_delta")
            coverage_text = f"coverage {focus.get('coverage_before', 'n/a')}→{coverage}" if coverage is not None else ""
            status_text = f"status {focus_transition.get('from')}→{focus_transition.get('to')}"
            details.append(" | ".join(part for part in [coverage_text, status_text] if part))
        if created and not details:
            details.append(f"creados: {', '.join(created[:2])}")
        if transitioned and not focus_transition:
            transition_labels = [item.get("label") for item in transitioned if item.get("label")]
            if transition_labels:
                details.append(f"transicionados: {', '.join(transition_labels[:2])}")
        if changes.get("resolved_conflicts"):
            details.append(f"resueltos: {', '.join(changes['resolved_conflicts'][:2])}")
        return "; ".join(details)
