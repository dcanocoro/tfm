from typing import Any, Dict, Optional


def resolve_focus_entity(ticker: str, company_name: Optional[str] = None, sector: Optional[str] = None) -> Dict[str, Any]:
    symbol = (ticker or "").strip().upper()
    if not symbol:
        raise ValueError("ticker is required")

    return {
        "symbol": symbol,
        "company_name": company_name or symbol,
        "sector": sector or "Unknown",
        "description": f"Focus entity resolved for {symbol}.",
    }


def ask_clarifying_question(goal_type: str, intent_summary: Optional[str] = None) -> Dict[str, Any]:
    summary = (intent_summary or "").strip()

    if goal_type == "ExplainCompany":
        question = "Que ticker o empresa quieres que explique?"
    elif goal_type in {"UpdateProfile", "ProfileReady"}:
        question = "Para ajustar el perfil, cual es tu tolerancia al riesgo (baja, media o alta)?"
    else:
        question = "Puedes concretar un poco mas tu objetivo de inversion para continuar?"

    if summary:
        question = f"{question} Contexto detectado: {summary[:120]}"

    return {"question": question}
