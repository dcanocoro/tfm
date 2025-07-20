# app/services/agents/endpoint.py
from __future__ import annotations
from typing import Optional, Dict, Any, List
import json
import re

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

# Dependencias externas (ajustar imports reales según tu repo)

from app.utils.logging.logger import get_logger  # logger estructurado
# except ImportError:  # fallback simple
#     import logging
#     logging.basicConfig(level=logging.INFO)
#     def get_logger(name: str):
#         return logging.getLogger(name)

try:
    from user_management.services.auth import get_current_user  # devuelve TokenData
    from user_management.schemas.token import TokenData
except ImportError:
    class TokenData(BaseModel):
        username: Optional[str]
        id: int = 0
    def get_current_user():  # type: ignore
        return TokenData(username="demo", id=0)

try:
    from db.session import get_db
except ImportError:
    def get_db():  # dummy generator
        class Dummy: ...
        yield Dummy()

try:
    from utils.config import Settings
    settings = Settings()
except Exception:  # pragma: no cover
    class DummySettings: MAX_AGENT_TOKENS = 4000
    settings = DummySettings()

from sqlalchemy.orm import Session  # tipo para hints

from .agent_state import AgentState, GLOBAL_STATE_STORE
from .planner import RuleBasedPlanner, PolicyPlanner, LLMPlanner, MockLLM, EpsilonGreedyBandit
from .meta_controller import MetaController, DecisionArbiter
from .execution import ExecutionEngine
from .learner import Learner
from .nodes import STEP_REGISTRY  # asegura registro de pasos
from .nodes import SUBWORKFLOWS  # puede usarse para validaciones

### nuevo

from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional, Dict, Any

from app.services.agents.agent_state import GLOBAL_STATE_STORE
from app.services.agents.plan.select_plan import CompositePlanner
from app.services.agents.execution import ExecutionEngine
from app.services.agents.agent_controller import AgentController
from app.services.agents.intent.intent_llm import LLMIntentDetector
from app.services.agents.intent.detect_intent import detect_intent_or_ask
from app.services.agents.llm_client import LLMClient
from app.services.agents.planner import RuleBasedPlanner, PolicyPlanner, LLMPlanner, MockLLM

router = APIRouter(prefix="/agent", tags=["agent"])

### Viejeo


logger = get_logger(__name__)


# --------- Intent Detector (Mock) ---------
TICKER_REGEX = re.compile(r"\b[A-Z]{2,6}\b")

class IntentDetector:
    def detect(self, message: str):
        message_up = message.lower()
        if any(w in message_up for w in ["compara", "comparar", "compare", "comparación"]):
            tickers = list({t for t in TICKER_REGEX.findall(message)})  # dedup
            if tickers:
                return "compare_stocks", {"tickers": tickers}
        return None, {}

intent_detector = IntentDetector()

# --------- Schemas ---------
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    user_feedback: Optional[float] = Field(None, ge=-1.0, le=1.0, description="Refuerzo explícito del usuario (-1 a 1)")
    session_id: Optional[str] = Field(None, description="Identificador de sesión (para múltiples hilos)")

class ChatResponse(BaseModel):
    answer: Optional[str]
    decided_action: Optional[str]
    intent: Optional[str]
    state: Dict[str, Any]
    planning_reason: Optional[str]
    reward: Optional[float]
    planner_candidates: Optional[List[Dict[str, Any]]] = None

# --------- Inicialización de Componentes (singleton simple) ---------
bandit = EpsilonGreedyBandit(epsilon=0.2)
rule_planner = RuleBasedPlanner()
policy_planner = PolicyPlanner(bandit)
llm_planner = LLMPlanner(MockLLM())
meta_controller = MetaController(max_tokens=getattr(settings, 'MAX_AGENT_TOKENS', 4000))
arbiter = DecisionArbiter(priority={"rule": 3, "policy": 2, "llm": 1})
exec_engine = ExecutionEngine(STEP_REGISTRY)
learner = Learner(bandit)

# --------- Persistencia de Estado por Usuario ---------
# Estrategia: almacenar snapshot en User.state['agent_sessions'][session_id]

def load_user_agent_state(db: Session, user: TokenData, session_id: Optional[str]) -> AgentState:
    # Para MVP: solo in-memory; si DB disponible, se podría fusionar
    key = f"u{user.id}:{session_id or 'default'}"
    return GLOBAL_STATE_STORE.get_or_create(key)

def persist_user_agent_state(db: Session, user: TokenData, session_id: Optional[str], state: AgentState):
    # Extender: escribir a User.state JSON en DB
    pass  # noop en MVP

# --------- Endpoint Protegido ---------
@router.post('/chat', response_model=ChatResponse, summary="Interacción con agente híbrido compare_stocks")
def chat(req: ChatRequest,
         db: Session = Depends(get_db),
         current_user: TokenData = Depends(get_current_user)):
    """Pipeline: Update -> Intent -> Plan -> Decide -> Execute -> Learn.
    Retorna respuesta final si el paso `llm_explain` fue producido.
    """
    session_key = f"u{current_user.id}:{req.session_id or 'default'}"
    logger.info("agent_chat_start")

    state = load_user_agent_state(db, current_user, req.session_id)

    # 1. Actualizar conversación
    state['conversation'].append({"role": "user", "content": req.message})
    logger.info("conversation_updated", new_message_length=len(req.message))

    # 2. Detectar intent y slots
    intent, slots = intent_detector.detect(req.message)
    if intent:
        state['intent'] = intent
        logger.info("intent_detected", intent=intent, slots=slots)
    for k, v in slots.items():
        state['slots'][k] = v

    if not state.get('intent'):
        logger.warning("no_intent_detected")
        return ChatResponse(answer="No detecto un intent soportado (usa 'compara <TICKERS>').", decided_action=None,
                             intent=None, state=state.snapshot(), planning_reason=None, reward=None)

    # 3. Planners -> candidatos
    try:
        all_candidates = []
        logger.info("planning_started", session_key=session_key, intent=state.get('intent'))
        for planner in (rule_planner, policy_planner, llm_planner):
            cands = planner.propose(state) or []
            if cands:
                logger.info("planner_proposals", splanner=planner.source, count=len(cands))
            all_candidates.extend(cands)
    except Exception as e:
        logger.exception("Planner failure", error=str(e))
        raise HTTPException(status_code=500, detail="Error en planificación")

    # Meta filtering
    candidates = meta_controller.filter(state, all_candidates)
    if len(candidates) < len(all_candidates):
        logger.info("meta_controller_filtered", before=len(all_candidates), after=len(candidates))

    decision = arbiter.decide(state, candidates)

    if not decision:
        logger.warning("no_decision_made", session_key=session_key, candidate_count=len(candidates))
        answer = state.get('last_answer') or "No tengo un siguiente paso claro. ¿Puedes reformular?"
        return ChatResponse(answer=answer, decided_action=None, intent=state.get('intent'),
                            state=state.snapshot(), planning_reason=None, reward=None,
                            planner_candidates=all_candidates)

    logger.info("decision_made", session_key=session_key, decision=decision)

    # Copia estado previo para reward
    prev_state = AgentState(**state.snapshot())

    chosen_action = decision['action']
    logger.info("execution_started",  action=chosen_action)

    # 4. Ejecución
    output = exec_engine.run_step(state, chosen_action)
    logger.info("execution_finished", action=chosen_action, output_type=output.get('type'))

    # 5. Respuesta al usuario
    if chosen_action == 'llm_explain' or (output['type'] == 'subworkflow' and any(o['name'] == 'llm_explain' for o in output.get('outputs', []))):
        answer = state['last_answer']
    else:
        answer = f"Ejecutado paso {chosen_action}. Continúo planificando..."

    # 6. Aprendizaje
    feedback = req.user_feedback if req.user_feedback is not None else 0.0
    reward = learner.compute_reward(prev_state, chosen_action, state, user_feedback=feedback, self_eval=0.5)
    learner.observe(prev_state, chosen_action, state, reward)
    logger.info("learning_step_completed", action=chosen_action, reward=reward)

    # 7. Anotar metadatos plan en último history_step (si el output fue step)
    try:
        if state['history_steps']:
            state['history_steps'][-1]['planner_source'] = decision['source'] if output['type'] == 'step' else 'composed'
            state['history_steps'][-1]['planner_reason'] = decision['reason'] if output['type'] == 'step' else 'subworkflow expansion'
    except Exception:  # no crítico
        logger.debug("No se pudo anotar planner metadata en history_steps")

    persist_user_agent_state(db, current_user, req.session_id, state)
    logger.info("state_persisted", session_key=session_key)

    logger.info("agent_chat_end", user_id=current_user.id, action=chosen_action, intent=state.get('intent'), reward=reward)

    return ChatResponse(
        answer=answer,
        decided_action=chosen_action,
        intent=state.get('intent'),
        state=state.snapshot(),
        planning_reason=decision.get('reason'),
        reward=reward,
        planner_candidates=all_candidates
    )


### nuevo


# --- Request / Response ---
class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None

class ChatResponse(BaseModel):
    answer: Optional[str]
    decided_action: Optional[str]
    state: Dict[str, Any]
    intent: Optional[str]
    planning_reason: Optional[str]

# --- Componentes ---
intent_detector = LLMIntentDetector(LLMClient())
planner = CompositePlanner([
    RuleBasedPlanner(),
    PolicyPlanner(None),
    LLMPlanner(MockLLM())
])
executor = ExecutionEngine()
controller = AgentController(planner=planner, executor=executor, max_steps=1)

# --- Endpoint ---
@router.post("/run", response_model=ChatResponse)
def chat(req: ChatRequest):
    session_key = f"default:{req.session_id or 'session'}"
    state = GLOBAL_STATE_STORE.get_or_create(session_key)
    state["conversation"].append({"role": "user", "content": req.message})

    # Detect intent
    early_response = detect_intent_or_ask(state, req.message)
    if early_response:
        return early_response

    # Run controller
    final_state = controller.run(state)
    last_step = final_state["history_steps"][-1] if final_state["history_steps"] else {}
    answer = final_state.get("last_answer") or f"Ejecutado paso: {last_step.get('name')}"

    return ChatResponse(
        answer=answer,
        decided_action=last_step.get("name"),
        intent=final_state.get("intent"),
        state=final_state.snapshot(),
        planning_reason=last_step.get("rationale")
    )