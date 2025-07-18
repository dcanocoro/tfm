app = FastAPI(title="Orquestador Agentes Finanzas", version="0.1.0")

class ChatRequest(BaseModel):
    message: str
    user_feedback: Optional[float] = None  # Permite reforzar

class ChatResponse(BaseModel):
    answer: Optional[str]
    decided_action: Optional[str]
    intent: Optional[str]
    state: Dict[str, Any]
    planning_reason: Optional[str]
    reward: Optional[float]

@app.post('/chat', response_model=ChatResponse)
def chat(req: ChatRequest):
    # 1. Actualizar conversación
    STATE['conversation'].append({"role": "user", "content": req.message})

    # 2. Detectar intent y slots (si nuevo mensaje puede actualizar)
    intent, slots = intent_detector.detect(req.message)
    if intent:
        STATE['intent'] = intent
    for k, v in slots.items():
        STATE['slots'][k] = v

    # 3. Planning + Decision
    decision = arbiter.decide(STATE)

    if not decision:
        answer = STATE.get('last_answer') or "No tengo un siguiente paso claro. ¿Puedes reformular?"
        return ChatResponse(answer=answer, decided_action=None, intent=STATE.get('intent'), state=STATE.snapshot(), planning_reason=None)

    # Copia estado previo para reward
    prev_state = AgentState()
    prev_state.update(json.loads(json.dumps(STATE.snapshot())))  # deep copy ligero

    chosen_action = decision['action']

    # 4. Ejecución
    output = exec_engine.run_step(STATE, chosen_action)

    # 5. Generar respuesta al usuario (si último paso produce explicación)
    answer = None
    if chosen_action == 'llm_explain' or (output['type'] == 'subworkflow' and any(o['name']=='llm_explain' for o in output['outputs'])):
        answer = STATE['last_answer']
    else:
        answer = f"Ejecutado paso {chosen_action}. Continúo planificando..."

    # 6. Aprendizaje
    feedback = req.user_feedback if req.user_feedback is not None else 0.0
    reward = learner.compute_reward(prev_state, chosen_action, STATE, user_feedback=feedback, self_eval=0.5)
    learner.observe(prev_state, chosen_action, STATE, reward)

    # 7. Guardar en hist steps (ya se hace en exec_engine); registrar metadatos en hist plan
    STATE['history_steps'][-1]['planner_source'] = decision['source'] if output['type']=='step' else 'composed'
    STATE['history_steps'][-1]['planner_reason'] = decision['reason'] if output['type']=='step' else 'subworkflow expansion'

    # 8. Responder
    return ChatResponse(
        answer=answer,
        decided_action=chosen_action,
        intent=STATE.get('intent'),
        state=STATE.snapshot(),
        planning_reason=decision.get('reason'),
        reward=reward
    )
