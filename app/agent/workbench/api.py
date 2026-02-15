import logging
import uuid
from datetime import datetime, timezone
from rdflib import Graph, Literal, RDF, URIRef, Namespace
from rdflib.namespace import XSD
from typing import Dict, Any, Optional

from app.agent.memory.belief import BeliefBase

logger = logging.getLogger(__name__)

EX = Namespace("http://fin-agent.org/memory/")

class WorkbenchAPI:
    def __init__(self, belief_base: BeliefBase):
        self.belief_base = belief_base
        self.session_id = belief_base.session_id

    def ensure_context(self):
        """
        Ensures a DeliberativeContext exists for this session in the *Workbench* graph.
        """
        context_uri = EX[f"DeliberativeContext_{self.session_id}"]
        # Check efficiently if it exists
        exists = self.belief_base.ask(f"ASK {{ <{context_uri}> a ex:DeliberativeContext }}", target="workbench")
        
        if not exists:
            g = Graph()
            g.bind("ex", EX)
            g.add((context_uri, RDF.type, EX.DeliberativeContext))
            g.add((context_uri, EX.createdAt, Literal(datetime.now(timezone.utc).isoformat(), datatype=XSD.dateTime)))
            
            # Link session -> context (stored in Workbench, but Session is in World)
            # This cross-graph link is fine as long as we query against Union or strict Target.
            session_uri = self.belief_base.get_session_uri()
            g.add((session_uri, EX.hasDeliberativeContext, context_uri))
            
            self.belief_base.merge_graph(g, target="workbench")
            logger.info(f"Initialized DeliberativeContext: {context_uri}")

    def set_conversation_intent(self, intent_dict: Dict[str, Any]):
        """
        Creates/Updates ConversationIntent in the workbench.
        """
        if not intent_dict:
            return

        run_id = str(uuid.uuid4())[:8]
        intent_uri = EX[f"ConversationIntent_{self.session_id}_{run_id}"]
        context_uri = EX[f"DeliberativeContext_{self.session_id}"]

        g = Graph()
        g.bind("ex", EX)
        g.add((intent_uri, RDF.type, EX.ConversationIntent))
        g.add((context_uri, EX.hasIntent, intent_uri))

        # Add properties
        summary = intent_dict.get("summary") or intent_dict.get("topic") or "General Inquiry"
        g.add((intent_uri, EX.summary, Literal(summary)))

        risk = intent_dict.get("risk_level")
        if risk:
            g.add((intent_uri, EX.riskLevel, Literal(risk)))
            
        for sector in intent_dict.get("sectors", []) or []:
             g.add((intent_uri, EX.interestedInSector, Literal(sector)))

        # We could delete old intent relation first if we want single active intent
        self.belief_base.update(f"PREFIX ex: <{EX}> DELETE WHERE {{ <{context_uri}> ex:hasIntent ?i }}", target="workbench")
        
        self.belief_base.merge_graph(g, target="workbench")
        logger.info(f"Set ConversationIntent: {intent_uri}")

    def activate_goal(self, goal_type: str, priority: float = 1.0, params: Dict[str, Any] = None):
        """
        Creates an ActiveGoal in the workbench.
        """
        goal_id = str(uuid.uuid4())[:8]
        goal_uri = EX[f"ActiveGoal_{self.session_id}_{goal_id}"]
        context_uri = EX[f"DeliberativeContext_{self.session_id}"]
        
        g = Graph()
        g.bind("ex", EX)
        g.add((goal_uri, RDF.type, EX.ActiveGoal))
        g.add((goal_uri, EX.goalType, Literal(goal_type)))
        g.add((goal_uri, EX.priority, Literal(priority)))
        g.add((goal_uri, EX.goalState, Literal("Open")))
        
        # Link to context
        g.add((context_uri, EX.hasActiveGoal, goal_uri))
        
        if params:
            import json
            g.add((goal_uri, EX.paramsJSON, Literal(json.dumps(params))))

        self.belief_base.merge_graph(g, target="workbench")
        logger.info(f"Activated Goal: {goal_type} ({goal_uri})")

    def set_focus(self, focus_uri_or_liteal: str):
        # Stub for future Phase
        pass
