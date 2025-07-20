# Documentación Detallada – Orquestador de Agentes para Flujos Financieros

> **Versión**: 0.1 (MVP demostrativo)
> **Caso de uso ilustrativo**: `compare_stocks` (Apple, Tesla, Amazon, …)

---

## 1. Propósito del Sistema

Transformar un microservicio orquestador basado en FastAPI en un **agente inteligente híbrido** capaz de:

1. Comprender intención y objetivos del usuario.
2. Planificar dinámicamente pasos o subworkflows (grafo de acciones).
3. Seleccionar el siguiente paso combinando reglas, política aprendida (bandit / futuro RL) y razonamiento semántico (LLM planner).
4. Ejecutar acciones (nodos) y subworkflows reutilizables.
5. Aprender de la experiencia (reward simple + logging de transiciones).
6. Evolucionar hacia estrategias más sofisticadas (contextual bandits, RL jerárquico, distillation en prompts LLM).

La **demostración** se centra en un único intent `compare_stocks` que activa el subworkflow: `fetch_financials → normalize_metrics → llm_explain`.

---

## 2. Estructura de Directorios (Fragmento Relevante)

```
app/services/agents/
  agent_state.py        # State Layer
  endpoint.py           # FastAPI endpoint / ciclo de interacción
  execution.py          # Execution Layer + subworkflow runner
  learner.py            # Learning Layer (bandit + reward)
  meta_controller.py    # MetaController + DecisionArbiter
  nodes.py              # Implementación de pasos (nodos) de negocio
  planner.py            # Planners: Regla, Policy (bandit), LLM (mock)
```

Otros módulos (db, user\_management, tools) quedan fuera del foco directo pero sirven para extender a fuentes reales de datos y control de usuarios.

---

## 3. Capas Arquitectónicas y su Mapeo

| Capa                     | Responsabilidad                                                                | Ficheros / Clases                                              |
| ------------------------ | ------------------------------------------------------------------------------ | -------------------------------------------------------------- |
| **State Layer**          | Representar todo el contexto observable y metadatos de ejecución               | `AgentState` (agent\_state.py)                                 |
| **Intent & Goal Layer**  | Extraer `intent` y `slots` del mensaje (en demo: placeholder en `endpoint.py`) | (Futuro: `intent_detector` real)                               |
| **Planning Layer**       | Generar candidatos de acciones                                                 | `RuleBasedPlanner`, `PolicyPlanner`, `LLMPlanner` (planner.py) |
| **Decision Arbitration** | Unificar candidatos, aplicar restricciones y decidir                           | `MetaController`, `DecisionArbiter` (meta\_controller.py)      |
| **Execution Layer**      | Ejecutar acción o subworkflow, actualizar estado                               | `ExecutionEngine` (execution.py) + `STEP_REGISTRY` (nodes.py)  |
| **Learning Layer**       | Calcular reward, actualizar política                                           | `Learner`, `EpsilonGreedyBandit` (learner.py / planner.py)     |

---

## 4. Flujo General (Turno de Conversación)

1. **Entrada**: Usuario envía mensaje `/chat` con texto + feedback opcional.
2. **Actualización de Conversación**: Se agrega a `STATE['conversation']`.
3. **Detección Intent/Slots**: `intent_detector.detect()` (mock) ajusta `STATE['intent']` y `STATE['slots']` (ej. `tickers=["AAPL","TSLA","AMZN"]`).
4. **Planificación**: Cada planner propone acciones:

   * `RuleBasedPlanner`: puede proponer `subworkflow:compare_stocks` (alto score).
   * `PolicyPlanner`: propone el *siguiente paso atómico* faltante.
   * `LLMPlanner`: (mock) genera puntuaciones semánticas sintéticas sobre pasos restantes.
5. **Filtrado Meta**: `MetaController.filter` elimina acciones costosas si se roza el límite de tokens.
6. **Decisión**: `DecisionArbiter` selecciona candidato (prioridad planner + score).
7. **Ejecución**: `ExecutionEngine.run_step` ejecuta acción o expande subworkflow.
8. **Respuesta Parcial / Final**: Si se genera explicación (`llm_explain`) se devuelve al usuario, sino mensaje de progreso.
9. **Reward**: `Learner.compute_reward` combina feedback, auto-evaluación y coste.
10. **Aprendizaje**: `Learner.observe` registra transición y actualiza bandit.
11. **Iteración**: Siguiente mensaje repite ciclo con estado enriquecido.

### Diagrama de Secuencia (Simplificado)

```mermaid
sequenceDiagram
    participant U as Usuario
    participant API as /chat Endpoint
    participant P as Planners
    participant A as Arbiter
    participant X as ExecutionEngine
    participant L as Learner
    U->>API: Mensaje ("Compara AAPL TSLA AMZN")
    API->>API: update conversation + intent/slots
    API->>P: propose(state)
    P-->>API: lista candidatos
    API->>A: decide(candidatos)
    A-->>API: acción elegida
    API->>X: run_step(acción)
    X-->>API: resultado paso/subworkflow
    API->>L: compute_reward + observe
    L-->>API: ack
    API-->>U: Respuesta (explicación o progreso)
```

---

## 5. Componentes Clave

### 5.1 AgentState

* Deriva de `dict` para serialización natural (JSON).
* Campos principales: `conversation`, `intent`, `slots`, `history_steps`, `meta(cost_tokens, start_time)`, `working_memory` (espacio volátil), `subworkflow_progress`, `last_answer`.
* `feature_vector()`: expone atributos resumidos para política aprendida (futuro: embedding contexto, complejidad query, latencia histórica, etc.).
* **Limitación actual**: estado global único (`STATE`), válido solo para demo single-user. Para multiusuario → mapear por `session_id` o `user_id` en caché (Redis) o BD.

### 5.2 Planners

#### RuleBasedPlanner

* Priorizado para rutas *seguras y determinísticas* (bootstrap rápido, bajo coste).
* En `compare_stocks` propone ejecutar directamente el subworkflow completo si aún no se ha iniciado.

#### PolicyPlanner (Bandit ε-Greedy)

* Maneja exploración vs explotación sobre pasos atómicos restantes.
* Estructura interna: `value_counts[action] = (estimated_value, n_updates)`.
* Extensión futura: contextual bandit usando `feature_vector()` (ej. LinUCB) antes de RL completo.

#### LLMPlanner (Mock)

* Simula razonamiento semántico (en producción: prompt estructurado y parse robusto).
* Decodifica líneas `step|score|reason`.
* Útil para introducir conocimiento cualitativo (ej. priorizar métricas dependiendo del perfil de riesgo del usuario).

### 5.3 MetaController

* Aplica *guard rails* de coste (tokens) y otras políticas globales (típicamente compliance, seguridad, límites regulatorios).
* Fácil de extender: añadir chequeos de **latencia acumulada**, **riesgo operativo**, **modo demo vs producción**.

### 5.4 DecisionArbiter

* Combina candidatos de múltiples planners.
* Estrategia de selección por tupla `(prioridad planner, score, random_tiebreak)`.
* Razonamiento guardado en `history_steps` para trazabilidad.

### 5.5 ExecutionEngine

* Ejecuta pasos registrados en `STEP_REGISTRY` (inyección de funciones puras → testable).
* Soporta `subworkflow:<name>`: iteración secuencial con idempotencia simple (omite pasos ya ejecutados).
* Podría evolucionar a un *scheduler* asincrónico (ej. pasos I/O-bound → `async def`).

### 5.6 Steps (Nodes)

Implementados en `nodes.py`:

| Paso                | Función                  | Datos producidos (working\_memory) | Coste tokens (mock) |
| ------------------- | ------------------------ | ---------------------------------- | ------------------- |
| `fetch_financials`  | Obtiene métricas brutas  | `raw_financials`                   | +50                 |
| `normalize_metrics` | Normaliza y agrega score | `normalized`                       | +30                 |
| `llm_explain`       | Genera explicación final | `last_answer`                      | +120                |

### 5.7 Subworkflow

```python
SUBWORKFLOWS = {
  "compare_stocks": ["fetch_financials", "normalize_metrics", "llm_explain"]
}
```

* Ventajas: Reutilizable, auditable, reduce complejidad de planificación temprana.
* Futuro: permitir **condiciones dinámicas** (branching) y **rollback compensatorio** para pasos fallidos.

### 5.8 Learning Layer

* `Learner.compute_reward`: `0.6 * user_feedback + 0.3 * self_eval - 0.1 * (tokens/1000)`.
* `self_eval`: placeholder (podría ser: coherencia interna, completitud slots, penalización por reintentos).
* `observe`: registra transición para entrenamiento offline / análisis.
* Evolución: almacenar en cola (Kafka) → job batch entrena modelos RL → actualización caliente de políticas.

---

## 6. Ciclo de Recompensa y Mejora

| Componente | Fase Actual                  | Evolución Propuesta                                           |
| ---------- | ---------------------------- | ------------------------------------------------------------- |
| Reward     | Lineal simple                | Reward multi-objetivo (tiempo, coste, satisfacción) + shaping |
| Política   | Bandit ε-greedy sin contexto | LinUCB / NeuralUCB → PPO / A2C jerárquico                     |
| Memoria    | Working memory in-process    | Redis + resumen vectorial para largo plazo                    |
| Evaluación | Self-eval fija               | Clasificador calidad + LLM critique + tests regresión         |

---

## 7. Ejemplo Paso a Paso – `compare_stocks`

1. Usuario: *“Compara Apple Tesla Amazon”*.
2. Intent detector → `intent = compare_stocks`, `slots['tickers'] = [AAPL, TSLA, AMZN]`.
3. Planners:

   * Regla: propone `subworkflow:compare_stocks` (score 0.95).
   * Policy: propondría `fetch_financials` (si no ejecutado) (score 0.6).
   * LLM: genera scores sintéticos.
4. Arbiter: Prioridad mayor a planner de reglas → selecciona subworkflow.
5. ExecutionEngine expande: ejecuta los 3 pasos en orden.
6. `llm_explain` produce explicación + ranking.
7. Reward calculado; bandit actualiza valor estimado de cada paso (aquí sólo habría logs porque fue subworkflow completo).
8. Respuesta devuelta al usuario con explicación textual.

---

## 8. Decisiones de Diseño Clave

| Decisión                     | Justificación                                | Alternativas                           |
| ---------------------------- | -------------------------------------------- | -------------------------------------- |
| `dict` para estado           | Serialización directa + flexibilidad         | `pydantic.BaseModel` (validación)      |
| Subworkflow estático inicial | Reduce complejidad de planificación temprana | Planificación paso a paso desde inicio |
| Bandit antes de RL           | Minimiza cold start y complejidad            | Entrar directo a RL (más coste)        |
| Mock LLM Planner             | Desacopla lógica semántica de infra          | Omitir y perder razonamiento textual   |
| Coste tokens simulado        | Demostración meta-control                    | Medición real via interceptores LLM    |

---

## 9. Extensibilidad

| Eje               | Cómo extender                                                                      |
| ----------------- | ---------------------------------------------------------------------------------- |
| Nuevos intents    | Añadir reglas de extracción slots + subworkflow/steps específicos                  |
| Nuevos pasos      | Implementar función + registrar en `STEP_REGISTRY`                                 |
| Política avanzada | Sustituir `EpsilonGreedyBandit` por contextual bandit (feature vector)             |
| Persistencia      | Migrar `STATE` a Redis / Postgres (serialización JSON)                             |
| Observabilidad    | Añadir tracing (OpenTelemetry) y métricas Prometheus (latencia por paso)           |
| Seguridad         | Integrar auth JWT (ya presente en user\_management) para aislar estado por usuario |

---

## 10. Gestión de Errores y Resiliencia (Futuro)

* **Retry Policy**: mantener contador de reintentos por paso.
* **Circuit Breaker** para pasos que dependen de APIs externas (financieras).
* **Fallback Planner**: si todos fallan, devolver acción `ask_clarification`.
* **Validación**: Normalizar inputs de usuario (tickers válidos, desduplicar, limitar N).

---

## 11. Persistencia de Estado (Roadmap)

| Grado    | Estrategia                           | Uso                                 |
| -------- | ------------------------------------ | ----------------------------------- |
| Demo     | Variable global                      | Single-user/local                   |
| Básico   | `dict` en Redis con TTL              | Sesiones chat multiusuario          |
| Completo | Tabla `agent_sessions` + `steps_log` | Analytics, replay, offline training |

---

## 12. Seguridad y Cumplimiento

* Separar *working memory* de *long-term memory* (evitar mezclar PII con datos de mercado).
* Limitar prompts a LLM con *policy filters* (guardrails) para evitar fuga de datos internos.
* Registrar toda recomendación como *explicación preliminar* (disclaimer regulatorio MiFID II en producción).

---

## 13. Métricas Operativas Sugeridas

| Métrica                       | Descripción                    | Objetivo                  |
| ----------------------------- | ------------------------------ | ------------------------- |
| `latency_step_ms`             | Tiempo ejecución de cada paso  | p95 < 500ms (excepto LLM) |
| `planner_agreement_ratio`     | % veces planners coinciden     | Diagnóstico coherencia    |
| `reward_avg_rolling`          | Media móvil reward             | Mejora progresiva > 0     |
| `token_cost_per_session`      | Suma tokens / sesión           | Optimización costes       |
| `subworkflow_completion_rate` | Ratio subworkflows completados | > 95%                     |

---

## 14. Evolución Hacia RL Jerárquico

1. Sustituir subworkflows por **opciones** (HRL): cada opción tiene política intra-opción + política superior.
2. Definir *termination condition* por opción (p.e. `normalized` disponible).
3. Recompensa densa parcial por paso + recompensa final (explicación satisfactoria + feedback usuario).
4. Buffer de experiencias → entrenamiento periódico (batch) → actualización caliente de pesos.

---

## 15. Ejemplo de Respuesta (Mock)

```text
Comparación sintetizada de acciones:
1. AAPL (score=0.42) -> PE 28.3, EBITDA% 31.0, ROE 55.0%, Deuda/Equity 1.50, Crec. Rev 7.0%
2. AMZN (score=0.01) -> ...
3. TSLA (score=-0.15) -> ...
Conclusión preliminar: AAPL presenta la mejor combinación relativa de métricas en esta muestra (mock).
```

---

## 16. Próximos Pasos Concretos

| Prioridad | Acción                                                        | Beneficio                    |
| --------- | ------------------------------------------------------------- | ---------------------------- |
| Alta      | Extraer `STATE` a gestor de sesiones (Redis)                  | Multiusuario real            |
| Alta      | Implementar intent detector real (RegEx + fallback LLM)       | Generalización intents       |
| Media     | Añadir contextual bandit con features                         | Mejor selección adaptativa   |
| Media     | Métricas Prometheus + tracing                                 | Observabilidad / tuning      |
| Baja      | Sustituir MockLLM por cliente OpenAI/Azure con prompt robusto | Razonamiento real            |
| Baja      | Guardar transiciones en cola (Kafka)                          | Escalado aprendizaje offline |

---

## 17. Limitaciones Actuales

* Concurrencia no segura (estado global mutable).
* Falta de autenticación asociada al flujo del agente (aunque módulo user\_management existe).
* Sin manejo explícito de expiración de sesión.
* Reward rudimentario y no contextual.
* LLM planner simulado, sin *chain-of-thought trimming* ni validación estructural.

---

## 18. Resumen Ejecutivo

Este MVP establece un **esqueleto funcional** de un orquestador inteligente híbrido: integra planificación multi-estrategia, ejecución de subworkflows reutilizables, logging de pasos y un ciclo de recompensa básico. Su diseño modular permite escalar gradualmente hacia un agente financiero robusto con aprendizaje continuo, control de costes y cumplimiento normativo.

---

**¿Siguiente iteración?** Puedo generar: (a) gestor de sesiones multiusuario, (b) contextual bandit, (c) integración real con API financiera, (d) prompts LLM productivos. Indica la prioridad y avanzamos.
