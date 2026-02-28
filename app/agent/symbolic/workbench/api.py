import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from rdflib import Graph, Literal, RDF
from rdflib.namespace import XSD

from app.agent.common.memory.belief import BeliefBase
from app.agent.symbolic.namespaces import EX, FIN

logger = logging.getLogger(__name__)


class WorkbenchAPI:
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base
        self.session_id = belief_base.session_id

    def ensure_context(self):
        """Ensures a DeliberativeContext exists and is linked from the session."""
        context_uri = EX[f"DeliberativeContext_{self.session_id}"]

        exists = self.belief_base.ask(
            f"PREFIX fin: <{FIN}> ASK {{ <{context_uri}> a fin:DeliberativeContext }}",
            target="workbench",
        )

        if not exists:
            g_wb = Graph()
            g_wb.bind("ex", EX)
            g_wb.bind("fin", FIN)

            g_wb.add((context_uri, RDF.type, FIN.DeliberativeContext))
            g_wb.add((context_uri, EX.createdAt, Literal(datetime.now(timezone.utc).isoformat(), datatype=XSD.dateTime)))

            ws_uri = EX[f"WorkingSet_{self.session_id}"]
            g_wb.add((ws_uri, RDF.type, FIN.WorkingSet))
            g_wb.add((context_uri, FIN.workingSet, ws_uri))

            self.belief_base.merge_graph(g_wb, target="workbench")
            logger.info("Initialized DeliberativeContext and WorkingSet in Workbench: %s", context_uri)

        session_uri = self.belief_base.get_session_uri()
        link_exists = self.belief_base.ask(
            f"PREFIX ex: <{EX}> ASK {{ <{session_uri}> ex:hasDeliberativeContext <{context_uri}> }}",
            target="world",
        )

        if not link_exists:
            g_world = Graph()
            g_world.bind("ex", EX)
            g_world.add((session_uri, EX.hasDeliberativeContext, context_uri))
            self.belief_base.merge_graph(g_world, target="world")
            logger.info("Linked Session -> DeliberativeContext in World")

    def set_conversation_intent(self, intent_dict: Dict[str, Any]):
        """Creates/updates ConversationIntent in the workbench."""
        if not intent_dict:
            return

        run_id = str(uuid.uuid4())[:8]
        intent_uri = EX[f"ConversationIntent_{self.session_id}_{run_id}"]
        context_uri = EX[f"DeliberativeContext_{self.session_id}"]

        g = Graph()
        g.bind("ex", EX)
        g.bind("fin", FIN)
        g.add((intent_uri, RDF.type, FIN.ConversationIntent))
        g.add((context_uri, FIN.conversationIntent, intent_uri))

        summary = intent_dict.get("summary") or intent_dict.get("topic") or "General Inquiry"
        g.add((intent_uri, EX.summary, Literal(summary)))

        normalized_intent = intent_dict.get("normalized_intent_type")
        intent_type = normalized_intent or intent_dict.get("intent_type") or "AnswerUser"
        g.add((intent_uri, EX.intentType, Literal(intent_type)))

        risk = intent_dict.get("risk_level")
        if risk:
            g.add((intent_uri, EX.riskLevel, Literal(risk)))

        ticker = intent_dict.get("ticker")
        if ticker:
            g.add((intent_uri, EX.focusTicker, Literal(str(ticker).upper())))

        for sector in intent_dict.get("sectors", []) or []:
            g.add((intent_uri, EX.interestedInSector, Literal(sector)))

        self.belief_base.update(
            f"""
            PREFIX fin: <{FIN}>
            DELETE {{ <{context_uri}> fin:conversationIntent ?i }}
            WHERE {{ <{context_uri}> fin:conversationIntent ?i }}
            """,
            target="workbench",
        )

        self.belief_base.merge_graph(g, target="workbench")
        logger.info("Set ConversationIntent: %s", intent_uri)

    def activate_goal(self, goal_type: str, priority: float = 1.0, params: Dict[str, Any] = None):
        """Backward-compatible wrapper for single-goal activation."""
        self.replace_active_goals([(goal_type, priority, params or {})])

    def replace_active_goals(self, goals: List[Tuple[str, float, Dict[str, Any]]]):
        """Idempotently replaces all active goals in the current context."""
        context_uri = EX[f"DeliberativeContext_{self.session_id}"]

        self.belief_base.update(
            f"""
            PREFIX fin: <{FIN}>
            DELETE {{ <{context_uri}> fin:activeGoals ?g . ?g ?p ?o }}
            WHERE {{
                <{context_uri}> fin:activeGoals ?g .
                OPTIONAL {{ ?g ?p ?o }}
            }}
            """,
            target="workbench",
        )

        if not goals:
            return

        g = Graph()
        g.bind("ex", EX)
        g.bind("fin", FIN)

        for goal_type, priority, params in goals:
            goal_id = str(uuid.uuid4())[:8]
            goal_uri = EX[f"ActiveGoal_{self.session_id}_{goal_id}"]

            g.add((goal_uri, RDF.type, FIN.ActiveGoal))
            g.add((goal_uri, FIN.goalType, Literal(goal_type)))
            g.add((goal_uri, FIN.priority, Literal(float(priority), datatype=XSD.decimal)))
            g.add((goal_uri, FIN.goalState, Literal("Open")))
            g.add((context_uri, FIN.activeGoals, goal_uri))

            if params:
                g.add((goal_uri, EX.paramsJSON, Literal(json.dumps(params))))
                ticker = params.get("ticker")
                if ticker:
                    g.add((goal_uri, EX.focusTicker, Literal(str(ticker).upper())))

        self.belief_base.merge_graph(g, target="workbench")
        logger.info("Replaced active goals with %d item(s)", len(goals))

    def set_goal_state(self, goal_uri: str, state: str):
        """Updates a goal state in the workbench graph."""
        self.belief_base.update(
            f"""
            PREFIX fin: <{FIN}>
            DELETE {{ <{goal_uri}> fin:goalState ?old }}
            INSERT {{ <{goal_uri}> fin:goalState "{state}" }}
            WHERE  {{ OPTIONAL {{ <{goal_uri}> fin:goalState ?old }} }}
            """,
            target="workbench",
        )

    def set_focus(self, focus_uri_or_liteal: str):
        # Stub for future phase
        pass
