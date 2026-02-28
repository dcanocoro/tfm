from __future__ import annotations
import re
from typing import Any, Dict, Tuple

from .goals import DEFAULT_GOAL_ID, GOAL_SPECS

def map_intent_to_goal(intent: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """Mapea la intención extraída (NLP) a un ID de GoalSpec y sus parámetros normalizados."""
    intent = intent or {}
    raw_intent_type = intent.get("intent_type") or DEFAULT_GOAL_ID
    intent_type = str(raw_intent_type)
    normalized_intent_type = re.sub(r"[\s_-]+", "", intent_type).lower()
    params: Dict[str, Any] = {}

    if intent.get("ticker"):
        params["ticker"] = str(intent["ticker"]).upper()
    elif intent.get("symbol"):
        params["ticker"] = str(intent["symbol"]).upper()
    elif intent.get("summary"):
        match = re.search(r"\b[A-Z]{1,5}\b", str(intent["summary"]))
        if match:
            params["ticker"] = match.group(0).upper()

    alias_map = {
        "thesisgenerated": "ThesisGenerated",
        "generatethesis": "ThesisGenerated",
        "fullanalysis": "ThesisGenerated",
        "explainticker": "ExplainCompany",
        "companyquery": "ExplainCompany",
        "explaincompany": "ExplainCompany",
        "companyoverview": "ExplainCompany",
        "updateprofile": "UpdateProfile",
        "adjustrisk": "UpdateProfile",
        "answeruser": "AnswerUser",
        "generalquery": "AnswerUser",
        "generalquestion": "AnswerUser",
    }
    mapped_goal = alias_map.get(normalized_intent_type)
    if mapped_goal:
        return mapped_goal, params

    for goal_id, spec in GOAL_SPECS.items():
        normalized_aliases = {
            re.sub(r"[\s_-]+", "", str(alias)).lower()
            for alias in spec.intent_types
        }
        if normalized_intent_type in normalized_aliases:
            return goal_id, params

    return DEFAULT_GOAL_ID, params
