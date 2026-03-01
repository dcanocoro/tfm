import json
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


def ask_clarifying_question(
    goal_type: str,
    user_text: Optional[str] = None,
    activation_summary: Optional[str] = None,
    goal_params_json: Optional[str] = None,
) -> Dict[str, Any]:
    summary = (activation_summary or "").strip()
    params: Dict[str, Any] = {}
    if goal_params_json:
        try:
            params = json.loads(goal_params_json)
        except Exception:
            params = {}

    if goal_type == "ExplainCompany" and not params.get("ticker"):
        question = "Que ticker o empresa quieres que explique?"
    elif goal_type in {"UpdateProfile", "ProfileReady"}:
        question = "Para ajustar el perfil, cual es tu tolerancia al riesgo (baja, media o alta)?"
    else:
        question = "Puedes concretar un poco mas tu objetivo de inversion para continuar?"

    if user_text:
        question = f"{question} Mensaje actual: {user_text[:120]}"
    if summary:
        question = f"{question} Contexto detectado: {summary[:120]}"

    return {"question": question}
