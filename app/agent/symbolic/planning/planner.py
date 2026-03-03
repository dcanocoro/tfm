from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.knowledge_model import (
    ARTIFACT_SPECS,
    GOALS,
    GOAL_SPECS,
    OPERATORS,
    ArtifactSpec,
    GoalSpec,
    OperatorSpec,
)
from app.agent.symbolic.planning import HeuristicPolicy, PlannerPolicy, PolicyDecision

logger = logging.getLogger(__name__)


@dataclass
class PlannerContext:
    """Contexto inmutable para una iteración de planificación."""
    workbench_snapshot: Optional[Dict[str, Any]]
    execution_history: List[str]
    active_goal: Optional[Dict[str, Any]]
    active_spec: Optional[GoalSpec]
    goal_uri_by_type: Dict[str, str]
    active_artifact: Optional[Dict[str, Any]] = None
    active_artifact_spec: Optional[ArtifactSpec] = None
    artifact_complete: bool = False
    artifact_max_depth_hint: int = 0
    intent_type: Optional[str] = None
    has_draft_answer: bool = False
    has_final_answer: bool = False
    control_facts: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TargetGoal:
    """Objetivo específico (o subobjetivo) que el planificador intenta resolver."""
    goal_id: str
    spec: GoalSpec
    uri: Optional[str]
    params: Dict[str, Any]
    satisfied: bool = False
    parent_goal_id: Optional[str] = None
    parent_spec: Optional[GoalSpec] = None
    parent_uri: Optional[str] = None
    completed_subgoal_uris: List[str] = field(default_factory=list)


@dataclass
class SymbolicPlanResult:
    """Resultado de un paso de planificación."""

    kind: str  # "action", "finish", "fail", "ask_user"
    selected_operator: Optional[OperatorSpec] = None
    valid_operators: List[OperatorSpec] = field(default_factory=list)
    answer: Optional[str] = None
    why: str = ""
    policy_name: Optional[str] = None
    decision: Dict[str, Any] = field(default_factory=dict)
    fallback_used: bool = False
    target_goal_id: Optional[str] = None


class SymbolicPlanner:
    """
    Planificador Simbólico Principal.
    
    Responsable de:
    1. Determinar el objetivo activo (Goal) basándose en el estado del Workbench.
    2. Calcular operadores candidatos válidos (Precondiciones).
    3. Invocar la política (Heurística o LLM) para seleccionar la mejor acción.
    4. Aplicar guardrails de seguridad y actualizar el estado de los objetivos.
    """
    def __init__(
        self,
        belief_base: BeliefBase,
        policy: Optional[PlannerPolicy] = None,
        loop_guard_window: int = 8,
        loop_guard_max_repeats: int = 3,
    ):
        self.belief_base = belief_base
        self.operators = OPERATORS
        self.goals = GOALS
        self.operator_by_id = {op.id: op for op in self.operators}
        self.policy = policy or HeuristicPolicy()
        self._safety_policy = HeuristicPolicy()
        self.loop_guard_window = loop_guard_window
        self.loop_guard_max_repeats = loop_guard_max_repeats
        self._latest_control_facts: Dict[str, Any] = {}

    def plan(
        self,
        workbench_snapshot: Optional[Dict[str, Any]] = None,
        execution_history: Optional[List[str]] = None,
    ) -> SymbolicPlanResult:
        """Wrapper síncrono para aplan()."""
        try:
            asyncio.get_running_loop()
            raise RuntimeError("Use 'await SymbolicPlanner.aplan(...)' inside an async context.")
        except RuntimeError as exc:
            if "inside an async context" in str(exc):
                raise
            return asyncio.run(self.aplan(workbench_snapshot=workbench_snapshot, execution_history=execution_history))

    async def aplan(
        self,
        workbench_snapshot: Optional[Dict[str, Any]] = None,
        execution_history: Optional[List[str]] = None,
    ) -> SymbolicPlanResult:
        """
        Ejecuta un ciclo de planificación asíncrono.

        Pasos:
        1. Derivar contexto (Snapshot + Historia).
        2. Resolver objetivo target (Goal/Subgoal activo).
        3. Verificar si el objetivo ya está satisfecho (Finish).
        4. Identificar operadores candidatos (Precondiciones).
        5. Decisión de Política (Selección de acción).
        6. Validación y Guardrails.
        7. Actualización de estado de objetivos.
        """
        # 1. Derivar contexto (Snapshot + Historia)
        ctx = self._derive_context(workbench_snapshot, execution_history)
        
        # 2. Resolver objetivo target (Goal/Subgoal activo)
        target = self._resolve_target_goal(ctx.active_goal, ctx.active_spec, ctx.goal_uri_by_type)

        # 2b. Guardrail de ambigüedad: preguntar al usuario antes de planificar acciones.
        if target and bool((target.params or {}).get("ambiguous")):
            decision = PolicyDecision(
                kind="ask_user",
                answer=self._clarifying_question(target.goal_id, target.params),
                why=f"Goal '{target.goal_id}' marked as ambiguous during activation.",
                policy_name="guardrail",
            )
            self._apply_goal_state_updates(target, decision)
            return self._to_plan_result(decision, [], target)

        # 3. Verificar si el objetivo ya está satisfecho (Finish)
        if target and target.satisfied and self._can_finish(target):
            decision = PolicyDecision(
                kind="finish",
                answer=self._build_finish_answer(target),
                why=f"Goal '{target.goal_id}' is already satisfied.",
                policy_name="guardrail",
            )
            self._apply_goal_state_updates(target, decision)
            return self._to_plan_result(decision, [], target)

        # 3b. Fallback: Verificar objetivos legacy si no hay target activo
        if not target and self._all_legacy_goals_met():
            decision = PolicyDecision(
                kind="finish",
                answer=self._read_terminal_answer("ThesisGenerated", {}) or "Analysis complete.",
                why="All legacy goals returned True.",
                policy_name="guardrail",
            )
            return self._to_plan_result(decision, [], target=None)

        # 4. Identificar operadores candidatos (Precondiciones + Loop Guard)
        candidate_operators = self._feasible_candidates(target, ctx)
        if not candidate_operators:
            if target:
                decision = PolicyDecision(
                    kind="ask_user",
                    answer=self._clarifying_question(target.goal_id, target.params),
                    why=f"No executable operators for goal '{target.goal_id}'.",
                    policy_name="guardrail",
                )
                self._apply_goal_state_updates(target, decision)
                return self._to_plan_result(decision, [], target)
            return SymbolicPlanResult(
                kind="fail",
                answer="I cannot proceed. No valid actions available given current belief state.",
                why="No operator precondition met.",
                policy_name="guardrail",
            )

        # 5. Decisión de Política (Selección de acción via Heurística o LLM)
        policy_context = {
            "execution_history": ctx.execution_history,
            "intent_type": ctx.intent_type,
            "operator_bias": list(target.spec.operator_bias) if target else [],
            "artifact_id": ctx.active_artifact_spec.id if ctx.active_artifact_spec else None,
            "artifact_sections": [
                {
                    "id": sec.get("id"),
                    "required": bool(sec.get("required")),
                    "status": sec.get("status"),
                }
                for sec in (ctx.active_artifact or {}).get("sections", [])
            ],
            "artifact_complete": ctx.artifact_complete,
            "max_depth_hint": ctx.artifact_max_depth_hint,
            "has_draft_answer": ctx.has_draft_answer,
            "has_final_answer": ctx.has_final_answer,
        }
        decision = await self.policy.adecide(
            target_goal=self._target_to_policy_payload(target),
            candidate_operators=candidate_operators,
            context=policy_context,
        )

        # 6. Validación y Guardrails (Asegurar que la acción es válida)
        decision = await self._validate_and_gate(decision, target, candidate_operators, policy_context)
        
        # 7. Actualización de estado de objetivos (InProgress, Blocked, Satisfied)
        self._apply_goal_state_updates(target, decision)
        
        return self._to_plan_result(decision, candidate_operators, target)

    def _derive_context(
        self,
        workbench_snapshot: Optional[Dict[str, Any]],
        execution_history: Optional[List[str]],
    ) -> PlannerContext:
        """Construye el contexto de planificación a partir del snapshot del workbench."""
        active_goal, active_spec = self._get_active_goal(workbench_snapshot)
        active_artifact, active_artifact_spec = self._active_artifact_payload(workbench_snapshot)
        intent_type = None
        if workbench_snapshot:
            intent_type = (
                (workbench_snapshot.get("activation") or {}).get("goal_id")
                or (active_goal or {}).get("goal_type")
            )
        control_facts = dict((workbench_snapshot or {}).get("control_facts") or {})
        self._latest_control_facts = dict(control_facts)
        return PlannerContext(
            workbench_snapshot=workbench_snapshot,
            execution_history=list(execution_history or []),
            active_goal=active_goal,
            active_spec=active_spec,
            goal_uri_by_type=self._goal_uri_map(workbench_snapshot),
            active_artifact=active_artifact,
            active_artifact_spec=active_artifact_spec,
            artifact_complete=self._is_artifact_complete(active_artifact, active_artifact_spec),
            artifact_max_depth_hint=self._artifact_max_depth_hint(active_artifact, active_artifact_spec),
            intent_type=intent_type,
            has_draft_answer=self._has_control_fact(control_facts, "draftReady"),
            has_final_answer=self._has_control_fact(control_facts, "finalAnswerReady"),
            control_facts=control_facts,
        )

    def _resolve_target_goal(
        self,
        active_goal: Optional[Dict[str, Any]],
        active_spec: Optional[GoalSpec],
        goal_uri_by_type: Dict[str, str],
    ) -> Optional[TargetGoal]:
        """Determina si perseguir el objetivo principal o descender a un subobjetivo insatisfecho."""
        if not active_goal or not active_spec:
            return None

        params = dict(active_goal.get("params") or {})
        completed_subgoal_uris: List[str] = []
        active_uri = active_goal.get("uri")
        active_id = active_spec.id

        for subgoal_id in active_spec.subgoals:
            sub_spec = GOAL_SPECS.get(subgoal_id)
            if not sub_spec:
                continue
            sub_uri = goal_uri_by_type.get(subgoal_id)
            if self._is_goal_satisfied(sub_spec, params):
                if sub_uri:
                    completed_subgoal_uris.append(sub_uri)
                continue
            return TargetGoal(
                goal_id=subgoal_id,
                spec=sub_spec,
                uri=sub_uri,
                params=params,
                satisfied=False,
                parent_goal_id=active_id,
                parent_spec=active_spec,
                parent_uri=active_uri,
                completed_subgoal_uris=completed_subgoal_uris,
            )

        return TargetGoal(
            goal_id=active_id,
            spec=active_spec,
            uri=active_uri,
            params=params,
            satisfied=self._is_goal_satisfied(active_spec, params),
            completed_subgoal_uris=completed_subgoal_uris,
        )

    def _feasible_candidates(self, target: Optional[TargetGoal], ctx: PlannerContext) -> List[OperatorSpec]:
        """Filtra operadores por precondiciones (SPARQL), bias del objetivo y loop guards."""
        valid_operators = [op for op in self.operators if self.belief_base.ask(op.precondition)]
        if not valid_operators:
            return []

        candidate_operators = valid_operators
        if target and target.spec.operator_bias:
            bias = set(target.spec.operator_bias)
            candidate_operators = [op for op in valid_operators if op.id in bias]
            if not candidate_operators:
                return []

        if ctx.active_artifact_spec and ctx.active_artifact_spec.operator_bias:
            artifact_bias = set(ctx.active_artifact_spec.operator_bias)
            scoped = [op for op in candidate_operators if op.id in artifact_bias]
            if scoped:
                candidate_operators = scoped

        non_clarifying = [op for op in candidate_operators if op.id != "AskClarifyingQuestion"]
        if non_clarifying:
            candidate_operators = non_clarifying

        if self._is_depth_exhausted(ctx):
            finalizers = [op for op in candidate_operators if op.id in {"FinalizeAnswer", "GenerateThesis"}]
            if finalizers:
                candidate_operators = finalizers

        recent = ctx.execution_history[-self.loop_guard_window :]
        loop_safe = [
            op for op in candidate_operators if recent.count(op.id) < self.loop_guard_max_repeats
        ]
        if loop_safe:
            candidate_operators = loop_safe
        else:
            logger.info("Loop guard removed all candidates for target=%s", target.goal_id if target else None)
            candidate_operators = []

        return candidate_operators

    async def _validate_and_gate(
        self,
        decision: PolicyDecision,
        target: Optional[TargetGoal],
        candidate_operators: List[OperatorSpec],
        policy_context: Dict[str, Any],
    ) -> PolicyDecision:
        """Valida la decisión de la política contra los candidatos factibles y el estado del objetivo."""
        candidate_ids = {op.id for op in candidate_operators}
        if decision.kind == "action":
            if decision.operator_id in candidate_ids:
                return decision
            return await self._safety_action(
                reason=f"Rejected invalid action '{decision.operator_id}' not in feasible candidates.",
                target=target,
                candidates=candidate_operators,
                policy_context=policy_context,
            )

        if decision.kind == "finish":
            if self._can_finish(target):
                return decision
            return await self._safety_action(
                reason="Rejected finish decision because goal is not satisfied yet.",
                target=target,
                candidates=candidate_operators,
                policy_context=policy_context,
            )

        if decision.kind == "ask_user":
            return decision

        return await self._safety_action(
            reason=f"Policy returned '{decision.kind}', applying safe fallback.",
            target=target,
            candidates=candidate_operators,
            policy_context=policy_context,
        )

    async def _safety_action(
        self,
        reason: str,
        target: Optional[TargetGoal],
        candidates: List[OperatorSpec],
        policy_context: Dict[str, Any],
    ) -> PolicyDecision:
        if not candidates:
            return PolicyDecision(kind="fail", why=reason, policy_name="guardrail")
        heuristic = await self._safety_policy.adecide(
            target_goal=self._target_to_policy_payload(target),
            candidate_operators=candidates,
            context=policy_context,
        )
        heuristic.fallback_used = True
        heuristic.why = f"{reason} {heuristic.why}".strip()
        if heuristic.policy_name:
            heuristic.policy_name = f"{heuristic.policy_name}+guardrail"
        else:
            heuristic.policy_name = "guardrail"
        return heuristic

    def _apply_goal_state_updates(self, target: Optional[TargetGoal], decision: PolicyDecision) -> None:
        """Actualiza el estado (Satisfied, InProgress, Blocked) de los objetivos en el grafo."""
        if not target:
            return

        for subgoal_uri in target.completed_subgoal_uris:
            self._set_goal_state(subgoal_uri, "Satisfied")

        if decision.kind == "action":
            self._set_goal_state(target.uri, "InProgress")
            if target.parent_uri:
                self._set_goal_state(target.parent_uri, "InProgress")
            return

        if decision.kind in {"ask_user", "fail"}:
            self._set_goal_state(target.uri, "Blocked")
            if target.parent_uri:
                self._set_goal_state(target.parent_uri, "InProgress")
            return

        if decision.kind == "finish":
            if self._is_goal_satisfied(target.spec, target.params) or self._read_terminal_answer(target.goal_id, target.params):
                self._set_goal_state(target.uri, "Satisfied")
            else:
                self._set_goal_state(target.uri, "InProgress")

            if target.parent_spec and target.parent_uri:
                if self._is_goal_satisfied(target.parent_spec, target.params):
                    self._set_goal_state(target.parent_uri, "Satisfied")
                else:
                    self._set_goal_state(target.parent_uri, "InProgress")

    def _to_plan_result(
        self,
        decision: PolicyDecision,
        valid_operators: List[OperatorSpec],
        target: Optional[TargetGoal],
    ) -> SymbolicPlanResult:
        selected = None
        if decision.operator_id:
            selected = next((op for op in valid_operators if op.id == decision.operator_id), None)
            if not selected:
                selected = self.operator_by_id.get(decision.operator_id)
        return SymbolicPlanResult(
            kind=decision.kind,
            selected_operator=selected,
            valid_operators=valid_operators,
            answer=decision.answer,
            why=decision.why,
            policy_name=decision.policy_name,
            decision=decision.raw_decision or {"kind": decision.kind, "operator_id": decision.operator_id},
            fallback_used=decision.fallback_used,
            target_goal_id=target.goal_id if target else None,
        )

    def _target_to_policy_payload(self, target: Optional[TargetGoal]) -> Optional[Dict[str, Any]]:
        if not target:
            return None
        return {
            "goal_id": target.goal_id,
            "params": target.params,
            "satisfied": target.satisfied,
            "parent_goal_id": target.parent_goal_id,
        }

    def _build_finish_answer(self, target: TargetGoal) -> str:
        return self._read_terminal_answer(target.goal_id, target.params) or "Goal satisfied."

    def _can_finish(self, target: Optional[TargetGoal]) -> bool:
        control_facts = dict(self._latest_control_facts or {})
        if not control_facts:
            control_facts = self._runtime_control_facts()
        has_final_answer = self._has_control_fact(control_facts, "finalAnswerReady")
        has_final_thesis = self._has_control_fact(control_facts, "thesisReady")

        # Snapshot control fact is authoritative and short-circuits finish checks.
        if has_final_answer:
            return True

        # Control facts are authoritative for terminal completion.
        if target and target.goal_id == "ThesisGenerated" and has_final_thesis:
            return True
        if target is None and (has_final_answer or has_final_thesis):
            return True

        enforce_artifact = (not target) or (
            target is not None
            and target.parent_goal_id is None
            and target.goal_id in {"AnswerUser", "ExplainCompany", "ThesisGenerated"}
        )
        if enforce_artifact:
            if target and target.goal_id in {"AnswerUser", "ExplainCompany"} and not has_final_answer:
                return False
            if target and target.goal_id == "ThesisGenerated" and not has_final_thesis:
                return False
            if not target and not (has_final_answer or has_final_thesis):
                return False
        if target:
            if self._is_goal_satisfied(target.spec, target.params):
                return True
            if target.goal_id in {"AnswerUser", "ExplainCompany"} and has_final_answer:
                return True
            if target.goal_id == "ThesisGenerated" and has_final_thesis:
                return True
            if self._read_terminal_answer(target.goal_id, target.params):
                return True
            if target.parent_goal_id and self._read_terminal_answer(target.parent_goal_id, target.params):
                return True
            return False
        if has_final_answer or has_final_thesis:
            return True
        return bool(self._read_terminal_answer("AnswerUser", {}) or self._read_terminal_answer("ThesisGenerated", {}))

    def _all_legacy_goals_met(self) -> bool:
        for goal in self.goals:
            if not self.belief_base.ask(goal["condition"]):
                return False
        return True

    def _has_control_fact(self, control_facts: Dict[str, Any], predicate: str) -> bool:
        return bool(control_facts.get(predicate) is True)

    def _get_active_goal(self, workbench_snapshot: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[GoalSpec]]:
        if not workbench_snapshot:
            return None, None

        goals = workbench_snapshot.get("active_goals") or []
        filtered = [g for g in goals if (g.get("state") or "Open") in {"Open", "InProgress", "Blocked"}]
        if not filtered:
            return None, None

        active_goal = sorted(filtered, key=lambda g: float(g.get("priority", 0.0)), reverse=True)[0]
        goal_type = active_goal.get("goal_type")
        return active_goal, GOAL_SPECS.get(goal_type)

    def _goal_uri_map(self, workbench_snapshot: Optional[Dict[str, Any]]) -> Dict[str, str]:
        goal_map: Dict[str, str] = {}
        if not workbench_snapshot:
            return goal_map
        for goal in workbench_snapshot.get("active_goals") or []:
            goal_type = goal.get("goal_type")
            goal_uri = goal.get("uri")
            if goal_type and goal_uri:
                goal_map[goal_type] = goal_uri
        return goal_map

    def _active_artifact_payload(
        self,
        workbench_snapshot: Optional[Dict[str, Any]],
    ) -> Tuple[Optional[Dict[str, Any]], Optional[ArtifactSpec]]:
        if not workbench_snapshot:
            return None, None
        artifact = workbench_snapshot.get("active_artifact")
        if not artifact:
            return None, None
        artifact_type_id = artifact.get("artifact_type_id")
        spec = ARTIFACT_SPECS.get(artifact_type_id) if artifact_type_id else None
        return artifact, spec

    def _is_artifact_complete(
        self,
        active_artifact: Optional[Dict[str, Any]],
        active_spec: Optional[ArtifactSpec],
    ) -> bool:
        facts = self._runtime_control_facts()
        if self._has_control_fact(facts, "finalAnswerReady") or self._has_control_fact(facts, "thesisReady"):
            return True
        if active_spec and self.belief_base.ask(active_spec.completion_condition):
            return True
        if not active_artifact:
            return False
        sections = active_artifact.get("sections") or []
        required_sections = [s for s in sections if bool(s.get("required"))]
        if not required_sections:
            return False
        return all((s.get("status") or "").lower() in {"filled", "complete", "done"} for s in required_sections)

    def _artifact_max_depth_hint(
        self,
        active_artifact: Optional[Dict[str, Any]],
        active_spec: Optional[ArtifactSpec],
    ) -> int:
        if active_artifact and active_artifact.get("max_depth_hint") is not None:
            try:
                return int(active_artifact.get("max_depth_hint") or 0)
            except Exception:
                return 0
        if active_spec:
            return int(active_spec.max_depth_hint)
        return 0

    def _is_depth_exhausted(self, ctx: PlannerContext) -> bool:
        if ctx.artifact_max_depth_hint <= 0:
            return False
        return len(ctx.execution_history) >= ctx.artifact_max_depth_hint

    def _active_artifact_spec_from_belief(self) -> Optional[ArtifactSpec]:
        rows = self.belief_base.select(
            """
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?artifact_type WHERE {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeArtifact ?art .
                ?art ex:artifactTypeId ?artifact_type .
            } LIMIT 1
            """,
            target="workbench",
        )
        if not rows:
            return None
        artifact_type = rows[0].get("artifact_type")
        return ARTIFACT_SPECS.get(artifact_type) if artifact_type else None

    def _is_goal_satisfied(self, spec: GoalSpec, params: Dict[str, Any]) -> bool:
        query = spec.condition_template or spec.condition
        query = self._render_condition(query, params)
        if query is None:
            return False
        return self.belief_base.ask(query)

    def _runtime_control_facts(self) -> Dict[str, Any]:
        rows = self.belief_base.select(
            """
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?draft ?final ?thesis WHERE {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                OPTIONAL { ?ctx ex:draftReady ?draft }
                OPTIONAL { ?ctx ex:finalAnswerReady ?final }
                OPTIONAL { ?ctx ex:thesisReady ?thesis }
            } LIMIT 1
            """,
            target="workbench",
        )
        if not rows:
            return {}
        row = rows[0]
        return {
            "draftReady": str(row.get("draft") or "").strip().lower() == "true",
            "finalAnswerReady": str(row.get("final") or "").strip().lower() == "true",
            "thesisReady": str(row.get("thesis") or "").strip().lower() == "true",
        }

    def _render_condition(self, raw_query: str, params: Dict[str, Any]) -> Optional[str]:
        query = raw_query
        for key, value in (params or {}).items():
            safe = str(value).replace('"', '\\"')
            query = query.replace("{" + key + "}", safe)

        unresolved = re.findall(r"\{[A-Za-z_][A-Za-z0-9_]*\}", query)
        if unresolved:
            logger.debug("Unresolved condition placeholders: %s", unresolved)
            return None
        return query

    def _set_goal_state(self, goal_uri: Optional[str], state: str) -> None:
        if not goal_uri:
            return
        try:
            self.belief_base.update(
                f"""
                PREFIX fin: <http://fin-agent.org/ontology/>
                DELETE {{ <{goal_uri}> fin:goalState ?old }}
                INSERT {{ <{goal_uri}> fin:goalState "{state}" }}
                WHERE  {{ OPTIONAL {{ <{goal_uri}> fin:goalState ?old }} }}
                """,
                target="workbench",
            )
        except Exception as exc:
            logger.warning("Could not update goal state for %s: %s", goal_uri, exc)

    def _read_terminal_answer(self, goal_id: Optional[str], params: Dict[str, Any]) -> Optional[str]:
        if goal_id in {"AnswerUser", "ExplainCompany"}:
            rows = self.belief_base.select(
                """
                PREFIX fin: <http://fin-agent.org/ontology/>
                PREFIX ex: <http://fin-agent.org/memory/>
                SELECT ?content WHERE {
                    ?s a ex:Session ; ex:hasAnswer ?a .
                    ?a a fin:AgentResponse ;
                       fin:answerStatus ?status ;
                       fin:answerContent ?content .
                    FILTER(STR(?status) = "Delivered")
                } LIMIT 1
                """,
                target="world",
            )
            if rows:
                return rows[0].get("content")

        if goal_id == "ThesisGenerated":
            rows = self.belief_base.select(
                """
                PREFIX fin: <http://fin-agent.org/ontology/>
                PREFIX ex: <http://fin-agent.org/memory/>
                SELECT ?content WHERE {
                    ?s a ex:Session ; ex:hasThesis ?t .
                    ?t a fin:InvestmentThesis ;
                       fin:thesisStatus ?status ;
                       fin:thesisContent ?content .
                    FILTER(STR(?status) = "Finalized")
                } LIMIT 1
                """,
                target="world",
            )
            if rows:
                return rows[0].get("content")
        return None

    def _clarifying_question(self, goal_id: str, params: Dict[str, Any]) -> str:
        ambiguity_reason = (params or {}).get("ambiguity_reason")
        if ambiguity_reason:
            return f"Necesito aclarar un punto antes de continuar: {ambiguity_reason}"
        if goal_id == "ExplainCompany" and not params.get("ticker"):
            return "Que ticker o empresa quieres que analice?"
        if goal_id in {"UpdateProfile", "ProfileReady"}:
            return "Para ajustar el perfil, cual es tu tolerancia al riesgo (baja, media o alta)?"
        return "Necesito un poco mas de contexto para continuar. Que objetivo exacto quieres lograr?"
