# Guía de Consideraciones Transversales de la Arquitectura

> **Objetivo**: Proporcionar a los desarrolladores una visión **auto‑contenida** y accionable sobre los aspectos transversales (cross‑cutting concerns) del código mostrado: *logging, autorización y gestión de usuarios, configuración, estructura de endpoints y schemas, persistencia y acceso a datos, flujo de workflows / agentes, métricas y extensibilidad*. El texto referencia ubicaciones y símbolos concretos para que NO sea necesario abrir los archivos.

---

## 1. Visión General de Capas

| Capa                           | Responsabilidad Principal                           | Artefactos Clave (archivo → símbolo)                                                                                                    |
| ------------------------------ | --------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| Configuración                  | Parametrizar secrets, DB, OpenAI                    | `utils/config.py → Settings` (propiedades computadas `DATABASE_URL`, `LOG_DATABASE_URL`)                                                |
| Persistencia (Core)            | ORM modelos de negocio/finanzas                     | `tools/models.py → BalanceSheet, IncomeStatement, DailyPrice`                                                                           |
| Persistencia (Usuarios & Logs) | Usuarios, interacciones, logs estructurados         | `user_management/models/user.py → User`; `user_management/models/interaction.py → InteractionLog`; `utils/logging/models.py → LogEntry` |
| Sesiones DB                    | Crear `engine`, `SessionLocal`, dependencia FastAPI | `db/session.py → engine, SessionLocal, get_db()`                                                                                        |
| Gestión Usuarios & Auth        | CRUD, hashing, JWT, interacción                     | `user_management/repositories/users.py`; `user_management/services/auth.py`                                                             |
| Workflows LLM                  | Ejecución de flujos concretos y memoria             | `services/workflows/* → (OpenAIWorkflow, FinancialQAWorkflow)`                                                                          |
| Motor de Agentes               | Planificación, ejecución, aprendizaje               | `services/agents/* → agent_state.py, planner.py, execution.py, learner.py, meta_controller.py, endpoint.py`                             |
| API Layer (Endpoints)          | Rutas HTTP públicas / protegidas                    | `routes/workflows.py`, `user_management/routes/user.py`, `services/agents/endpoint.py` (define `/chat`)                                 |
| Logging Transversal            | Captura estructurada + DB handler                   | `utils/logging/logger.py → init_logging(), DBHandler`; `utils/logging/middleware.py → LoggingMiddleware`                                |

---

## 2. Configuración (`utils/config.py`)

### 2.1 Clase `Settings`

* Hereda de `BaseSettings` (pydantic-settings) y lee variables de entorno (`env_file='.env'`).
* Campos sensibles: `OPENAI_API_KEY`, `SECRET_KEY`.
* Construcción dinámica de URLs:

  * `DATABASE_URL`: si existe `DB_HOST` → Postgres `postgresql+psycopg2://user:pass@host:port/db`; si no → SQLite local `sqlite:///app.db`.
  * `LOG_DATABASE_URL`: análogo para base de logging.
* **Riesgo**: defaults poco seguros (`SECRET_KEY="secret"`, API key dummy). En producción forzar ausencia de defaults y validación.

### 2.2 Buenas Prácticas Recomendadas

| Tema                    | Acciones                                                                                         |
| ----------------------- | ------------------------------------------------------------------------------------------------ |
| Segregación entornos    | Variables `.env.development`, `.env.staging`, `.env.production` + `ENV` selector.                |
| Rotación secretos       | Integrar con gestor (Vault, AWS SM).                                                             |
| Límite tokens / modelos | Externalizar `OPENAI_MODEL_DEFAULT`, `MAX_HISTORY`, `MAX_TOKENS` en `Settings`.                  |
| Validaciones            | Añadir método `model_post_init` para assert de coherencia (p.e. Postgres requiere credenciales). |

---

## 3. Logging Transversal

### 3.1 Flujo

1. Inicialización: `init_logging()` configura `structlog` y añade `DBHandler` al root logger.
2. Handler `DBHandler.emit()` persiste cada `LogEntry` a la DB (tabla `logs`), campos: `level`, `message`, `timestamp`, `context` (JSON libre).
3. Obtención de logger: `get_logger(__name__)` devuelve un logger estructurado (soporta `logger.info("msg", clave=valor)` → serialización JSON).
4. Middleware `LoggingMiddleware`: registra cada petición HTTP (`logger.info("request", method=..., path=...)`) y la respuesta (`status_code`).

### 3.2 Uso en Código

| Localización                            | Ejemplo                                                                | Comentario                                |
| --------------------------------------- | ---------------------------------------------------------------------- | ----------------------------------------- |
| `routes/workflows.py`                   | `logger.info("Financial QA requested", symbol=req.symbol)`             | Añade campo estructurado `symbol` en log. |
| `services/workflows/financial_qa.py`    | Múltiples `self.logger.info` y `self.logger.error(..., exc_info=True)` | Traza cada intento de tool call.          |
| `user_management/repositories/users.py` | `logger.warning("Email already registered", email=payload.email)`      | Alertas de validaciones.                  |

### 3.3 Recomendaciones

* **Context Enrichment**: Implementar un processor structlog que inyecte `request_id`, `user_id` (si autenticado) → correlación.
* **Separación de Niveles**: En `FinancialQAWorkflow`, usar `debug` para dumps de mensajes LLM grandes.
* **Retención**: Si se usa SQLite para logs, planificar rotación; en Postgres, particionado por fecha.
* **Observabilidad**: Añadir export a Prometheus (contador por `level`, histograma latencias).

---

## 4. Autenticación y Gestión de Usuarios

### 4.1 JWT (`user_management/services/auth.py`)

* Autenticación con esquema `HTTPBearer` (header `Authorization: Bearer <token>`).
* Creación de token: `create_access_token(data, expires_delta)` → añade `exp` (default **30 min**). Campo `sub` = username y `id` = id numérico.
* Verificación: `verify_token()` decodifica con `SECRET_KEY`, algoritmo HS256. Errores → `HTTP_401`.
* Dependencia de ruta: `get_current_user()` retorna `TokenData(username, id)`.

### 4.2 Hashing

* Bcrypt via `passlib` (`CryptContext`). Métodos: `get_password_hash()`, `verify_password()` definidos tanto en `auth.py` como en `user_management/utils/hashing.py` (duplicación → consolidar).

### 4.3 Flujo de Signup/Login (`user_management/routes/user.py`)

1. `POST /signup`: valida unicidad email (consulta `User.email`). Crea `User` con `hashed_password`.
2. `POST /login`: `authenticate_user()` verifica password; si ok → devuelve JSON con `access_token` y `token_type`.
3. Rutas protegidas (`/me`, `/me/state`, `/me/interactions`) dependen de `get_current_user`.

### 4.4 Gestión de State Persistente de Usuario

* Campo JSON `User.state` usado por `OpenAIWorkflow.run_with_memory()` para persistir historial bajo clave `chat_history`.
* Helpers: `get_user_state(db, user_id)` y `patch_user_state(db, user_id, patch)` (merge superficial). **Nota**: En `user_management/routes/user.py` hay UN BUG: se llama `repo.get_user_state(db, current.username)` pasando *username* donde se espera *user\_id (int)*. Igual en `patch_my_state` y `my_interactions`. Debe usarse `current.id`.

### 4.5 Recomendaciones Seguridad

| Área          | Mejora                                                                                                                                       |
| ------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| Expiración    | Configurar `ACCESS_TOKEN_EXPIRE_MINUTES` (actual 3600 en Settings, pero `create_access_token` default 30 min — inconsistencia). Sincronizar. |
| Scope/Claims  | Añadir `roles` o `permissions` en payload para autorización fina.                                                                            |
| Revocación    | Lista negra tokens (Redis) o refresh tokens rotativos.                                                                                       |
| Rate limiting | Integrar middleware (SlowAPI) por `user_id` / IP para endpoints sensibles (`/financial-qa`).                                                 |
| Auditoría     | Guardar IP y user-agent en `InteractionLog.meta_data`.                                                                                       |

---

## 5. Estructura y Estilo de Endpoints

### 5.1 Endpoints Principales

| Ruta               | Método    | Handler (archivo → función)                     | Auth                        | Descripción                                                        |
| ------------------ | --------- | ----------------------------------------------- | --------------------------- | ------------------------------------------------------------------ |
| `/workflow/openai` | POST      | `routes/workflows.py → execute_openai_workflow` | Sí (dep `get_current_user`) | Llama a workflow OpenAI con o sin memoria (header `X-Use-Memory`). |
| `/financial-qa`    | POST      | `routes/workflows.py → financial_qa`            | No (actual)                 | Preguntas financieras usando loop tool LLM (recomendado proteger). |
| `/chat`            | POST      | `services/agents/endpoint.py → chat`            | No (actual)                 | Interacción con agente planificador + bandit.                      |
| `/signup`          | POST      | `user_management/routes/user.py → signup`       | Público                     | Alta usuario.                                                      |
| `/login`           | POST      | `... → login`                                   | Público                     | Obtiene JWT.                                                       |
| `/me`              | GET/PATCH | `... → get_me/update_me`                        | Sí                          | CRUD usuario autenticado.                                          |
| `/me/state`        | GET/PATCH | `...`                                           | Sí (BUG id)                 | Obtener / modificar `User.state`.                                  |
| `/me/interactions` | GET       | `...`                                           | Sí (BUG id)                 | Historial de interacciones.                                        |

### 5.2 Convenciones Observadas

* Uso de Pydantic Schemas con `response_model` (p.e. `/financial-qa` → `QAResponse`).
* Mezcla de *sync* y *async*: `financial_qa` es async (correcto porque llama a `await service.run(...)`), otros sync. Mantener coherencia.
* Header personalizado `X-Use-Memory` con alias en parámetro `use_memory: bool = Header(default=True, alias="X-Use-Memory")`.

### 5.3 Recomendaciones

| Tema              | Recomendación                                                          |
| ----------------- | ---------------------------------------------------------------------- |
| Versionado        | Prefijar `/api/v1/...` para estabilidad contratos.                     |
| Protecciones      | Proteger `/financial-qa` y `/chat` con auth para trazabilidad / coste. |
| Validación Inputs | Limitar longitud `WorkflowRequest.messages`, y tamaño `question`.      |
| OpenAPI Docs      | Añadir `tags` en `APIRouter()` y descripciones de security schemes.    |

---

## 6. Schemas (Pydantic)

### 6.1 Ejemplos Clave

| Schema            | Archivo                           | Campos Destacados                                                          | Observaciones                                                 |
| ----------------- | --------------------------------- | -------------------------------------------------------------------------- | ------------------------------------------------------------- |
| `WorkflowRequest` | `schemas/workflow.py`             | `model`, `messages: List[Message]`, `temperature (0–2)`, `max_tokens`      | Limitar `messages` length para evitar OOM.                    |
| `Message`         | idem                              | `role` (ejemplos: user/assistant/system), `content`                        | Podría usar `Literal` para roles → validación estricta.       |
| `QARequest`       | `schemas/financial_qa.py`         | `symbol`, `question`, `user_id?`                                           | `example` de `question` está con encoding corrupto (acentos). |
| `TokenData`       | `schemas/token.py`                | `username?`, `id`                                                          | `username` opcional, `id` requerido.                          |
| `User*`           | `user_management/schemas/user.py` | `UserCreate / UserOut / UserUpdate`                                        | `UserOut` incluye `state` y `preferences` (JSON).             |
| `ChatRequest`     | `services/agents/endpoint.py`     | `message`, `user_feedback?`                                                | `user_feedback` flotante (0–1 recomendado).                   |
| `ChatResponse`    | idem                              | `answer`, `decided_action`, `intent`, `state`, `planning_reason`, `reward` | Devuelve snapshot parcial de estado (sin `working_memory`).   |

### 6.2 Recomendaciones

| Área                 | Mejora                                                                                              |
| -------------------- | --------------------------------------------------------------------------------------------------- |
| Tipos                | Usar `Annotated` / `Field(regex=...)` para ticker (A-Z).                                            |
| Internacionalización | Campo `language` del usuario se podría usar para elegir prompts.                                    |
| Normalización        | Uniformar nombres: `meta_data` en modelo vs `metadata` en schema `InteractionOut` (inconsistencia). |

---

## 7. Acceso a Datos & ORM

### 7.1 Bases de Datos

* **Principal**: definida por `Settings.DATABASE_URL` (Postgres o SQLite). Modelos: `User`, `InteractionLog`, estados financieros (IncomeStatement, BalanceSheet, DailyPrice).
* **Logs**: DB separada `LOG_DATABASE_URL` con tabla `logs`.

### 7.2 Sesiones

* Creación: `db/session.py` crea `engine` y `SessionLocal`; dependencia `get_db()` yield + `finally: db.close()`.
* **Patrón**: Inyectar `Session` en rutas con `Depends(get_db)`. Para funciones internas (e.g. `query_financials`) se crea sesión manual (`SessionLocal()`) → *Recomendado* aceptar `db: Session | None` como parámetro para reutilizar sesión transaccional del request.

### 7.3 Modelos Financieros

| Modelo            | Clave Única                     | Campos Núcleo                                                                       |
| ----------------- | ------------------------------- | ----------------------------------------------------------------------------------- |
| `BalanceSheet`    | (`symbol`,`fiscal_date_ending`) | `total_assets`, `total_liabilities`, `total_shareholder_equity`                     |
| `IncomeStatement` | (`symbol`,`fiscal_date_ending`) | `total_revenue`, `gross_profit`, `operating_income`, `ebit`, `ebitda`, `net_income` |
| `DailyPrice`      | (`symbol`,`trade_date`)         | `open/high/low/close_price`, `volume`                                               |

### 7.4 Query Tool (`tools/query_financials.py`)

* `ALLOWED_METRICS`: mapea nombre → (modelo, columna)
* `FinancialQueryParams`: valida `metric_names` con `@validator` (legacy; en Pydantic v2 usar `@field_validator`).
* `query_financials(params)`:

  1. Itera métricas solicitadas.
  2. Para cada métrica construye `qry = db.query(column).filter(model.symbol == params.symbol.upper())`.
  3. Si `year` → filtra rango `[1 Jan .. 31 Dec]`, ordena desc y `limit(1)`. Retorna dict `{metric: value|None}` (float cast).
* Logging: `logger.info("Querying financials", symbol=..., metrics=...)` y `logger.info("Financial query completed")`.

### 7.5 Recomendaciones Persistencia

| Tema                | Mejora                                                                                                                                                  |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Transacciones       | Agrupar múltiples writes (signup + log inicial) en una sola transacción si aplica.                                                                      |
| Índices             | Revisar índice compuesto en `IncomeStatement` y `BalanceSheet` (ok). Añadir índice por `user_id` en `interactions` (ya primary + FK + timestamp index). |
| Conversión Numérica | Evitar cast directo a `float` si se requieren decimales exactos (usar `Decimal`).                                                                       |
| Migraciones         | Introducir Alembic; documentar script de upgrade.                                                                                                       |

---

## 8. Workflows LLM

### 8.1 `OpenAIWorkflow`

* **Método `run()`**: Llama a `client.chat.completions.create` con parámetros de `WorkflowRequest`. No memoria.
* **Método `run_with_memory()`**:

  1. Obtiene estado persistente del usuario: `user_state = get_user_state(db, current_user.id)`.
  2. Recupera `history = user_state.get(history_key, [])` (por defecto `chat_history`).
  3. Concatena con mensajes nuevos, poda a `max_history`.
  4. Llama OpenAI y añade respuesta del asistente.
  5. Persiste estado con `patch_user_state` y registra interacción vía `log_interaction`.
* **Errores**: Cualquier `OpenAIError` → log + `HTTPException(500)` con mensaje genérico.

### 8.2 `FinancialQAWorkflow`

* Sistema: Prompt pide traducir términos genéricos a métricas soportadas y explicar en español (roles: system + user). Máximo 2 ciclos tool.
* Loop: Para cada intento → `chat_completion(messages, [TOOL_SPEC])`.

  * Si modelo responde con `tool_calls`: parse JSON de argumentos, ejecuta `query_financials()`, añade mensaje `role="tool"` y repite.
  * Si responde texto final → retorna.
  * Tras 2 intentos sin respuesta final → devuelve fallback español.
* **Mejoras**: Validar tamaño de mensajes, manejar múltiples tool calls, controlar timeout.

### 8.3 Motor de Agentes (Conversacional)

* Endpoint `/chat` (ver sección 5) ejecuta pipeline Plan → Decide → Ejecuta → Aprende.
* Estado global único `STATE` (demo) — **no multicliente**.
* Planificadores: `RuleBasedPlanner`, `PolicyPlanner` (bandit epsilon‑greedy), `LLMPlanner` (mock). Prioridades manejadas por `DecisionArbiter` con tupla `(prioridad, score, random)`.
* Ejecución: `ExecutionEngine.run_step()` soporta `subworkflow:<name>` (expansión secuencial idempotente). Subworkflow `compare_stocks` = `[fetch_financials, normalize_metrics, llm_explain]`.
* Aprendizaje: `Learner.compute_reward()` = `0.6*user_feedback + 0.3*self_eval - 0.1*(delta_tokens/1000)`.
* Coste tokens simulado en cada step: `fetch_financials +=50`, `normalize_metrics +=30`, `llm_explain +=120` acumulando en `STATE['meta']['cost_tokens']`.

### 8.4 Recomendaciones

| Área            | Mejora                                                                                       |
| --------------- | -------------------------------------------------------------------------------------------- |
| Concurrencia    | Reemplazar estado global por almacenamiento por `user_id` + `session_id` (Redis JSON y TTL). |
| Métricas reales | Interceptar usage LLM para coste real en vez de valores mock.                                |
| Multi-step Tool | Extender `FinancialQAWorkflow` a plan multi-herramienta (pricing, fundamentals, sentiment).  |
| Robustez        | Añadir validación de argumentos tool (schema pydantic) y fallback si parse falla.            |
| Observabilidad  | Guardar `decision['reason']` y planner scores en tabla `interactions.meta_data`.             |

---

## 9. Gestión de Errores

| Contexto           | Implementado                                                                | Riesgos                                       | Recomendaciones                                                                          |
| ------------------ | --------------------------------------------------------------------------- | --------------------------------------------- | ---------------------------------------------------------------------------------------- |
| Rutas generales    | Uso de `HTTPException` en validaciones (ej. signup, login)                  | Mensajes directos al cliente                  | Centralizar handler para formatear estructura uniforme `{code, message, correlation_id}` |
| LLM Tool Loop      | `try/except` en ejecución herramienta, añade `{error: msg}` al mensaje tool | Posible loop sin final si modelo ignora error | Incluir contador de retries distinto; si error repetido → abortar con explicación.       |
| Bandit / Planner   | `except Exception as e: print(...)` en `DecisionArbiter`                    | Pérdida de logging estructurado               | Reemplazar `print` por `logger.exception` con metadata planner.                          |
| DB Handler Logging | `finally: session.close()` sin rollback en fallo `commit()`                 | Transacción atascada                          | Hacer rollback explícito en excepción.                                                   |

---

## 10. Seguridad & Compliance

| Área             | Estado Actual                                      | Mejora                                                              |
| ---------------- | -------------------------------------------------- | ------------------------------------------------------------------- |
| Autenticación    | JWT HS256 simple                                   | Considerar RS256 (clave privada/ pública) para rotación más segura. |
| Autorización     | Solo gate a algunas rutas (workflows openai)       | Aplicar a todos los endpoints de coste (LLM, financiero).           |
| Inyección Prompt | No filtrado del input usuario en prompts           | Introducir sanitizer o content filter (OpenAI Moderation).          |
| PII              | `User.state` puede contener datos arbitrarios      | Validar keys permitidas o almacenar separado de preferencias.       |
| Rate Limit       | Ausente                                            | Implementar Reverse Proxy (NGINX) + token bucket.                   |
| Logging Secrets  | Riesgo de loggear mensajes LLM con datos sensibles | Redactar patrones (emails, números) antes de log.                   |

---

## 11. Performance & Escalabilidad

| Vector                     | Observación                                                    | Acción Sugerida                                                           |
| -------------------------- | -------------------------------------------------------------- | ------------------------------------------------------------------------- |
| Concurrencia estado agente | Global `STATE` serial                                          | Migrar a almacenamiento concurrente (Redis) incluyendo locking optimista. |
| DB Sessions                | Creación por request ok; `query_financials` abre sesión propia | Inyectar sesión externa para batch queries.                               |
| Latencia LLM               | Sin timeout configurado                                        | Añadir `timeout` en cliente OpenAI o wrapper `asyncio.wait_for`.          |
| Métricas                   | No Prometheus                                                  | Exportar contadores (requests, errores, tokens).                          |
| Caching                    | Métricas financieras mock; reales serían repetitivas           | Introducir capa caché (TTL por símbolo / métrica / año).                  |

---

## 12. Patrones de Extensión

| Objetivo                 | Pasos Concretos                                                                                  | Archivos a Tocar                                                                         |
| ------------------------ | ------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------- |
| Nuevo Workflow LLM       | Crear clase derivada `Workflow` → implementar `run()` o async variant; añadir endpoint           | `services/workflows/<nuevo>.py`, `routes/workflows.py`                                   |
| Métrica Financiera Nueva | Añadir columna al modelo → migración Alembic → incluir en `ALLOWED_METRICS`                      | `tools/models.py`, `tools/query_financials.py`                                           |
| Nuevo Intent Agente      | Añadir nombre en detector (no mostrado), definir subworkflow y steps                             | `services/agents/nodes.py`, SUBWORKFLOWS (ubicación donde se define), planners si reglas |
| Paso Agente              | Implementar `step_<nombre>(state)` → registrar en `STEP_REGISTRY` + actualizar subworkflow       | `nodes.py`                                                                               |
| Política Avanzada        | Sustituir `EpsilonGreedyBandit` por clase contextual (features de `AgentState.feature_vector()`) | `planner.py`                                                                             |
| Persistir Logs Planner   | Extender `InteractionLog.meta_data` con `decision`                                               | `user_management/repositories/users.py` (log\_interaction)                               |

---

## 13. Checklist de Hardening (Aplicar Antes de Producción)

| Ítem                                                               | Estado                | Acción                                                                              |
| ------------------------------------------------------------------ | --------------------- | ----------------------------------------------------------------------------------- |
| Corregir BUG id/username en rutas `/me/state` y `/me/interactions` | ❌                     | Reemplazar `current.username` por `current.id` en llamadas repo.                    |
| Proteger `/financial-qa` y `/chat`                                 | ❌                     | Añadir dependencia `get_current_user`.                                              |
| Extraer secretos fuera del repo                                    | ⚠️                    | Usar variables entorno sin defaults triviales.                                      |
| Añadir tests para workflows                                        | ❌                     | Unit tests para: (a) subworkflow expansion; (b) reward; (c) tool loop con mock LLM. |
| Limitar tamaño historial LLM                                       | Parcial (solo memory) | Parametrizar límite en Settings y aplicar también a `FinancialQAWorkflow`.          |
| Instrumentación Prometheus                                         | ❌                     | Middleware + métricas de latencia, tokens.                                          |
| Sanitizar logs                                                     | ❌                     | Processor structlog que ofusque emails / tokens.                                    |
| Migraciones Alembic                                                | ❌                     | Inicializar script `alembic init` y generar cabezas.                                |
| Validar inputs ticker                                              | ❌                     | Regex `[A-Z]{1,6}` en schema.                                                       |

---

## 14. Ejemplo Integrado de Uso Seguro de Workflow con Memoria

```python
# Supuesto endpoint nuevo protegido
@router.post("/workflow/openai/secure", response_model=dict)
def secure_openai(body: WorkflowRequest, db: Session = Depends(get_db), user: TokenData = Depends(get_current_user)):
    wf = OpenAIWorkflow()
    try:
        return wf.run_with_memory(body, db=db, current_user=user, max_history=settings.MAX_HISTORY)
    except HTTPException as e:
        logger.error("Secure workflow failed", user_id=user.id, detail=e.detail)
        raise
```

**Puntos Clave**: Dependencias en orden (`db` antes de lógica), logging estructurado con `user_id`, uso de configuración parametrizada.

---

## 15. Roadmap Priorizado (Técnico)

| Prioridad | Tarea                                               | Justificación                              |
| --------- | --------------------------------------------------- | ------------------------------------------ |
| Alta      | Arreglar bug id/username & proteger endpoints coste | Evitar fuga de recursos, integridad datos. |
| Alta      | Externalizar estado agente (Redis)                  | Multiusuario / concurrencia.               |
| Alta      | Añadir migraciones Alembic                          | Evolución segura del esquema.              |
| Media     | Métricas + tracing (OTel)                           | Observabilidad para tuning coste LLM.      |
| Media     | Content filtering / prompt guardrails               | Riesgo reputacional y compliance.          |
| Media     | Política contextual bandit                          | Mejora selección pasos y coste tokens.     |
| Baja      | RS256 JWT + refresh tokens                          | Seguridad a largo plazo.                   |
| Baja      | Caché métrica financiera                            | Rendimiento consultivo.                    |

---

## 16. Resumen Ejecutivo

La arquitectura implementa un *núcleo modular* con capas claras: configuración, ORM, gestión de usuarios + auth, workflows LLM (con y sin memoria), y un motor de agente con planificación híbrida. Los *cross‑cutting concerns* están parcialmente cubiertos (logging estructurado, auth JWT, separación DB logs), pero faltan controles de seguridad ampliados, robustez en concurrencia y observabilidad profunda. Implementar el checklist y roadmap propuestos permitirá llevar el MVP a un entorno productivo seguro, escalable y mantenible.

---

**¿Siguiente paso?** Indica si deseas que prioricemos scripts de migración, refactor de auth, o implementación de cache / Redis. Puedo entregar plantillas concretas.
