from __future__ import annotations
import json
from typing import Any, Dict

from rdflib import URIRef, Literal
from rdflib.namespace import XSD

from app.tools.neural.context import ToolContext

USER_URI = "http://fin-agent.org/user/Alex"
EX = "http://fin-agent.org/memory/"

def persist_investor_profile(ctx: ToolContext, profile: Dict[str, Any]) -> str:
    """
    Persists key investor preferences into the BeliefBase (ontology graph).
    Requires ctx.belief_base.
    """
    if not ctx.belief_base:
        return "Error: belief_base not available in ToolContext."

    g = ctx.belief_base.graph
    user = URIRef(USER_URI)

    # Minimal set of triples (extend as you like)
    triples = [
        (user, URIRef(EX + "preferredRiskLevel"), Literal(profile.get("risk_level", ""))),
        (user, URIRef(EX + "timeHorizonYears"), Literal(profile.get("time_horizon_years", 0), datatype=XSD.integer)),
        (user, URIRef(EX + "liquidityNeeds"), Literal(profile.get("liquidity_needs", ""))),
        (user, URIRef(EX + "experienceLevel"), Literal(profile.get("experience_level", ""))),
    ]

    for s, p, o in triples:
        # naive approach: remove old values for predicate then add new
        g.remove((s, p, None))
        if str(o) != "":
            g.add((s, p, o))

    # preferred sectors (multi-valued)
    p_sector = URIRef(EX + "preferredSector")
    g.remove((user, p_sector, None))
    for sec in profile.get("preferred_sectors", []) or []:
        g.add((user, p_sector, Literal(str(sec))))

    ctx.belief_base.save()
    return "Investor profile persisted to BeliefBase."
