# Capítulo 3. Diseño arquitectónico de CogMate

Los capítulos anteriores han establecido el problema que motiva este trabajo: los agentes basados en modelos de lenguaje pueden actuar, usar herramientas y producir explicaciones aparentemente razonadas, pero esa competencia operativa no equivale necesariamente a deliberación explícita. En el sentido adoptado en esta tesis, deliberar no significa únicamente generar una cadena textual de razonamiento, sino mantener y transformar un estado epistémico estructurado, inspeccionable y sometido a reglas de cierre.

CogMate responde a este problema mediante una decisión arquitectónica fundacional: **el estado activo de la deliberación no reside en la ventana de contexto del LLM, sino en un grafo simbólico explícito**. El modelo de lenguaje participa en el proceso, pero no es el propietario soberano del estado. Su función es proponer contenido semántico; la arquitectura simbólica decide cómo representar, validar, transformar y cerrar ese contenido dentro de una estructura deliberativa.

A partir de esta decisión se derivan tres pilares:

1. **Estado deliberativo estructurado**, materializado en un *workbench* RDF separado de la memoria persistente del sistema.
2. **Interfaz neural-simbólica bidireccional**, donde el LLM propone contenido epistémico y el sistema simbólico lo valida, sitúa y aplica.
3. **Ciclo de control deliberativo**, basado en operadores con precondiciones, efectos, invariantes, heurística de orientación y condición interna de suficiencia.

La tesis arquitectónica del capítulo puede formularse así: CogMate no propone simplemente un agente con memoria, ni un LLM con herramientas, ni una capa simbólica explicativa añadida al final del proceso. Propone una arquitectura en la que la deliberación se convierte en un objeto de primera clase: explícito, manipulable, auditable y sujeto a condiciones internas de cierre.

---

# Pilar I — Estado deliberativo estructurado

## 3.1. El workbench como estructura de estado

El primer pilar de CogMate es la externalización del estado deliberativo en una estructura explícita denominada **workbench**. Esta decisión responde directamente a una limitación de los agentes LLM convencionales: cuando el razonamiento permanece absorbido por el contexto textual, los logs o una memoria no estructurada, resulta difícil determinar qué hipótesis están activas, qué evidencias las soportan, qué conflictos impiden el cierre o bajo qué condiciones una respuesta puede considerarse suficientemente justificada.

CogMate separa dos espacios de representación. El grafo **World** contiene conocimiento persistente o resultados ya comprometidos por el sistema. El grafo **Workbench**, en cambio, contiene el estado activo de una deliberación concreta: preguntas abiertas, hipótesis candidatas, evidencias disponibles, warrants inferenciales, lagunas, conflictos y supuestos. Esta separación está reflejada en la implementación mediante grafos diferenciados de `BeliefBase`: `world_graph`, `workbench_graph` y `tbox_graph`, junto con operaciones separadas de consulta y actualización sobre cada uno de ellos. 

La distinción no es solo técnica. World y Workbench representan dos niveles distintos de compromiso epistémico. Una entidad en el workbench sigue siendo provisional: puede ser reforzada, matizada, contradicha, retractada o sustituida. Una entidad en World representa un resultado que el sistema ha decidido conservar más allá del episodio deliberativo actual. Por eso, el cierre de una deliberación no consiste únicamente en producir texto, sino en trasladar una respuesta desde un espacio revisable hacia un espacio persistente de compromiso.

Desde un punto de vista formal, puede representarse el estado deliberativo de CogMate como:

[
W = (G_T, G_W, G_B, C, H)
]

donde:

* (G_T) es el grafo de esquema u ontología;
* (G_W) es el grafo World, que contiene conocimiento persistente;
* (G_B) es el grafo Workbench, que contiene el estado deliberativo activo;
* (C) es el contexto de ejecución de la sesión;
* (H) es el historial ordenado de operadores ejecutados.

La deliberación no se define entonces como una secuencia textual, sino como una trayectoria sobre estados:

[
W_0 \rightarrow W_1 \rightarrow ... \rightarrow W_n
]

Cada transición está mediada por un operador deliberativo. Esta formulación es deliberadamente modesta: no pretende constituir una semántica lógica completa del razonamiento, pero sí fija con precisión qué cuenta como estado, qué cuenta como transición y qué parte del sistema tiene autoridad para modificarlo.

El ciclo de vida del workbench es acotado. Se inicializa al comienzo de una interacción, se puebla mediante operadores y se cierra cuando el sistema alcanza una condición interna de suficiencia o cuando falla por ausencia de candidatos, error semántico o límite de pasos. En la implementación, el motor simbólico inicializa la sesión, limpia contenido deliberativo previo, registra el mensaje del usuario, evalúa el estado, selecciona operadores y ejecuta el ciclo `Plan → Execute → Update` hasta producir una respuesta o fallar. 

La relevancia del workbench reside en cuatro propiedades. Primero, permite **introspección estructural**: el planificador consulta directamente el estado mediante SPARQL y no necesita reconstruirlo desde texto libre. Segundo, permite **auditabilidad**: las transformaciones quedan registradas como cambios sobre entidades tipadas. Tercero, preserva la **separación entre lo provisional y lo comprometido**. Cuarto, permite definir condiciones internas de cierre sobre el propio estado.

Por tanto, el workbench no debe entenderse como una memoria ampliada. Es el soporte operativo de la deliberación.

## 3.2. El vocabulario epistémico: siete conceptos base y una especialización operativa

Para que el workbench sea deliberativo, no basta con que sea un grafo. Debe estar organizado mediante un vocabulario capaz de representar unidades funcionales de razonamiento. CogMate utiliza siete conceptos epistémicos base:

1. **Question**
2. **Hypothesis**
3. **Evidence**
4. **Warrant**
5. **Gap**
6. **Conflict**
7. **Assumption**

La implementación añade además `EpistemicSubQuestion` como especialización de `EpistemicQuestion`, no como octavo concepto epistémico independiente. Esta distinción es importante: la ontología declara la disyunción entre siete conceptos base y excluye explícitamente `EpistemicSubQuestion` de esa disyunción porque funciona como subclase de pregunta. 

La **Question** fija el foco de la deliberación. No representa simplemente el texto introducido por el usuario, sino aquello que debe ser resuelto. La **SubQuestion** permite descomponer la pregunta raíz en unidades parciales, pero sigue perteneciendo al dominio funcional de las preguntas.

La **Hypothesis** representa una respuesta candidata. Es el principal portador de compromiso provisional. Puede encontrarse abierta, soportada, refutada, incierta, desafiada o retractada, de acuerdo con los estados definidos en el registro epistémico de la implementación. 

La **Evidence** representa información relevante para una hipótesis. Puede proceder de documentos, datos, inferencias o declaraciones del usuario. Su función no es simplemente acumular datos, sino modificar el estado deliberativo al soportar, contradecir o resolver elementos del workbench.

El **Warrant** representa la conexión inferencial entre evidencia e hipótesis. Su función es hacer explícito por qué una evidencia cuenta como soporte o contradicción. Esto evita que el grafo sea una simple colección de afirmaciones y permite representar la estructura argumentativa mínima de una conclusión.

El **Gap** representa una carencia informativa. No expresa ignorancia genérica, sino una ausencia concreta que puede bloquear una hipótesis o impedir el cierre. La implementación distingue gaps bloqueantes, importantes y opcionales. 

El **Conflict** representa una tensión explícita entre elementos del workbench. Puede surgir entre hipótesis, evidencias, supuestos o warrants. La implementación distingue conflictos activos, resueltos o aceptados, así como severidades críticas, moderadas o menores. 

La **Assumption** representa un supuesto que sostiene una línea de razonamiento. Puede ser proporcionado por el usuario, derivado de conocimiento de dominio o inferido por el sistema. Además, puede ser activo, desafiado o retractado.

Este vocabulario no pretende agotar la teoría de la argumentación ni formalizar por completo una lógica de creencias. Su justificación es arquitectónica: cada concepto existe porque habilita operaciones necesarias para deliberar. En conjunto, permiten formular problemas, generar hipótesis, incorporar soporte, justificar inferencias, detectar carencias, representar tensiones, revisar compromisos y cerrar una respuesta.

La implementación refuerza esta idea mediante un `EpistemicConceptRegistry`, donde cada tipo declara estados válidos, atributos obligatorios, atributos opcionales y relaciones permitidas.  De este modo, el vocabulario no funciona solo como una taxonomía descriptiva, sino como una interfaz de validación para las transformaciones del estado.

---

# Pilar II — Interfaz bidireccional neural-simbólica

## 3.3. El problema de la interfaz

Una vez externalizado el estado en un grafo simbólico, surge una cuestión central: cómo debe interactuar el LLM con ese estado. CogMate adopta una respuesta basada en asimetría de roles.

El LLM no escribe libremente sobre el workbench. Tampoco decide autónomamente qué transición de estado debe aplicarse. Su función es generar contenido epistémico provisional bajo un contrato estructurado. El sistema simbólico, en cambio, consulta el estado, selecciona operadores, prepara el contexto, valida las propuestas y aplica únicamente aquellas mutaciones que respetan las restricciones del grafo.

Esta separación preserva el objetivo central de la arquitectura. Si el modelo pudiera modificar directamente el workbench, la supuesta estructura simbólica quedaría subordinada a una salida probabilística difícil de controlar. Si el modelo decidiera por sí mismo cuándo cerrar, el sistema volvería a depender de una impresión textual de suficiencia. CogMate evita ambas situaciones: el LLM propone; el sistema simbólico dispone.

La interfaz tiene dos direcciones:

* **Neural → simbólica**: el LLM genera propuestas epistémicas que pueden convertirse en efectos sobre el grafo.
* **Simbólica → neural**: el estado del workbench determina qué debe pedir el sistema al LLM, con qué operador, sobre qué foco y bajo qué restricciones.

Esta bidireccionalidad es una de las contribuciones más relevantes de la arquitectura. El grafo no es una memoria pasiva consultada por el modelo; es una estructura activa que orienta, limita y evalúa la generación.

## 3.4. Flujo neural→simbólico: propuestas, efectos y patches atómicos

En el flujo neural→simbólico, el LLM produce una salida estructurada que puede entenderse como una propuesta de modificación del estado. La implementación modela esta salida mediante un `OperatorOutput` que contiene un `EpistemicPayload`. Dicho payload se compone de efectos de tres tipos: `create`, `link` y `transition`. 

Formalmente, puede definirse el conjunto de efectos epistémicos como:

[
E = { create(c), link(c_i, r, c_j), transition(c, s') }
]

donde:

* (create(c)) introduce un nuevo concepto epistémico;
* (link(c_i, r, c_j)) crea una relación válida entre dos conceptos;
* (transition(c, s')) modifica el estado de un concepto existente.

Una propuesta del LLM no se aplica directamente. Primero se compila como un patch atómico:

[
P = (A^+, A^-, op, \Delta h)
]

donde (A^+) son triples a añadir, (A^-) triples a eliminar, (op) es el operador que origina la propuesta y (\Delta h) es la contribución heurística declarada o esperada. La implementación contiene precisamente esta noción en `AtomicPatch`, con listas de triples a añadir y eliminar, operador asociado y variación heurística. 

Antes de aplicarse, el patch pasa por varias validaciones:

1. El grafo destino debe ser válido: `workbench` o `world`.
2. Los conceptos creados deben existir en el registro epistémico.
3. Los atributos obligatorios deben estar presentes.
4. Los estados deben pertenecer a la máquina de estados del concepto.
5. Las relaciones deben ser válidas para el tipo de origen.
6. Las referencias deben resolverse contra el grafo existente o contra entidades creadas en el mismo batch.
7. El grafo resultante no debe violar invariantes.

Este último punto es especialmente importante. El sistema construye un grafo sombra, aplica sobre él los triples propuestos y ejecuta la comprobación de invariantes antes de modificar el estado real. Si hay violaciones, la propuesta se rechaza como `RejectedProposal`. 

Esta arquitectura evita describir el grounding como una simple “traducción” de texto a RDF. Lo que ocurre es más preciso: el LLM propone una mutación; el sistema la compila, la valida y solo entonces la incorpora. La autoridad final sobre el estado permanece en el componente simbólico.

## 3.5. Flujo simbólico→neural: el estado como presión de generación

La dirección inversa de la interfaz es igualmente importante. El sistema simbólico no solo recibe propuestas del LLM; también decide cuándo solicitarlas, sobre qué foco y con qué objetivo funcional.

En cada iteración, el planificador consulta el workbench y determina qué operadores son elegibles. Para ello, evalúa precondiciones SPARQL o precondiciones epistémicas sobre conceptos, estados y relaciones. La implementación contiene un `CandidateSelector` y un evaluador de precondiciones que filtran operadores en función del estado actual y, en el caso de operadores que lo exigen, de la suficiencia del estado. 

El LLM no recibe una instrucción genérica del tipo “razona sobre esto”. Recibe una tarea situada. Si el operador seleccionado es `Frame`, debe transformar la entrada en pregunta, subpreguntas, hipótesis y supuestos. Si es `Probe`, debe aportar evidencia o información relevante. Si es `Synthesize`, debe integrar elementos existentes. Si es `Reconsider`, debe revisar conflictos o supuestos desafiados. Si es `CommitAnswer`, debe producir una respuesta final a partir de un estado ya considerado suficiente.

Esta dinámica puede entenderse como una forma de presión abductiva del estado. El workbench expresa qué falta, qué está abierto, qué está en conflicto o qué puede cerrarse; el LLM propone una continuación semántica; el sistema valida si esa continuación encaja en el estado. La generación neuronal queda así orientada por necesidades epistémicas explícitas, no por una secuencia fija de prompts.

---

# Pilar III — Ciclo de control deliberativo

## 3.6. Operadores como reglas de transición sobre el workbench

El tercer pilar de CogMate es el ciclo que gobierna la evolución del workbench. La unidad central de ese ciclo es el **operador deliberativo**.

Un operador puede definirse como una regla de transición parcial:

[
op = (pre, bind, tool, eff, target, \Delta h)
]

donde:

* (pre) define las precondiciones de aplicabilidad;
* (bind) especifica cómo extraer argumentos del workbench;
* (tool) identifica la función neuronal o simbólica que genera la propuesta;
* (eff) declara los tipos de efectos esperados;
* (target) indica si la mutación se aplica sobre Workbench o World;
* (\Delta h) expresa la contribución heurística esperada.

La implementación recoge esta idea en las especificaciones de operadores (`OperatorSpec`) y en la lista `DELIBERATIVE_OPERATORS`, que contiene los cinco operadores principales: `Frame`, `Probe`, `Synthesize`, `Reconsider` y `CommitAnswer`. 

`Frame` inicializa la deliberación. Su precondición exige que exista un mensaje de usuario reciente y que no exista todavía una pregunta raíz en el workbench. Su función es convertir una entrada lingüística en una configuración epistémica inicial.

`Probe` busca o formula evidencia para un objetivo que requiere soporte adicional. Es un operador de exploración: reduce carencias informativas, pero no cierra por sí solo la deliberación.

`Synthesize` integra evidencia, hipótesis, warrants, gaps y conflictos. Su función es organizar el material disponible en una estructura inferencial más coherente.

`Reconsider` activa mecanismos de revisión cuando existen conflictos activos o supuestos desafiados. Sus efectos esperados incluyen transiciones sobre hipótesis y conflictos.  Este operador no constituye por sí solo una lógica no monótona completa, pero sí introduce mecanismos explícitos de retractación, debilitamiento y revisión de compromisos.

`CommitAnswer` produce la respuesta final y la traslada al grafo World. A diferencia de los demás operadores, su papel no es explorar ni reorganizar el estado, sino cerrar la deliberación cuando las condiciones internas lo permiten.

El conjunto de operadores define una gramática mínima de transformaciones deliberativas: iniciar, explorar, integrar, revisar y cerrar. Esta gramática no pretende cubrir todo posible razonamiento humano, pero sí proporciona una estructura operativa suficiente para el prototipo desarrollado.

## 3.7. Invariantes estructurales del estado

Además de precondiciones y efectos, CogMate incorpora invariantes sobre el workbench. Un invariante es una regla que debe cumplirse para que el estado resultante sea aceptable.

La implementación incluye un `InvariantChecker` con reglas como:

* una pregunta marcada como respondida debe tener enlace `answeredBy`;
* una hipótesis soportada debe tener evidencia de soporte;
* una hipótesis refutada debe tener evidencia contradictoria;
* una evidencia enlazada debe apuntar a una hipótesis mediante soporte o contradicción;
* un gap resuelto debe estar vinculado a evidencia que lo resuelve;
* un conflicto resuelto debe tener una resolución;
* una asunción no derrotabile no debe ser desafiada sin generar un conflicto. 

Estas reglas no convierten el sistema en una lógica formal completa, pero sí elevan el nivel de rigor respecto a un agente LLM convencional. El estado no se acepta únicamente porque el modelo haya producido una salida plausible; se acepta si la mutación propuesta conserva propiedades estructurales mínimas.

Formalmente, una transición puede expresarse como:

[
W_{t+1} = apply(P, W_t)
]

solo si:

[
pre_{op}(W_t) = true
]

[
valid(P, W_t) = true
]

[
Inv(W_{t+1}) = true
]

En caso contrario, la propuesta se rechaza o el ciclo falla. Esta formulación permite describir CogMate como un sistema de transición controlada sobre un grafo epistémico.

## 3.8. h(W): política heurística de orientación, no teoría de optimalidad

Para seleccionar entre operadores aplicables, CogMate introduce una función heurística (h(W)). Esta función evalúa el estado del workbench en términos de distancia interna al cierre. Sus términos pueden incluir preguntas abiertas, gaps bloqueantes, conflictos activos, hipótesis sin soporte, warrants cuestionados, supuestos desafiados o violaciones de invariantes.

Es importante formular esta pieza con precisión. (h(W)) no es una teoría general de la deliberación, no mide verdad objetiva y no garantiza optimalidad. Es una **política de diseño**: una señal estructural que ayuda al planificador a escoger la siguiente transformación razonable dado el estado actual.

La implementación refleja esta modestia. `HeuristicPolicy` ordena operadores candidatos usando el `expected_h_delta` declarado por cada operador y añade penalizaciones por repetición reciente.  Por tanto, el sistema no demuestra que la trayectoria seleccionada sea óptima; simplemente evita que la ejecución sea una secuencia rígida o una decisión opaca del LLM.

La utilidad de (h(W)) es arquitectónica. Un estado con gaps bloqueantes y conflictos activos debe presionar hacia `Probe` o `Reconsider`; un estado con evidencia sin integrar debe presionar hacia `Synthesize`; un estado sin pregunta raíz debe presionar hacia `Frame`; un estado suficiente debe habilitar `CommitAnswer`.

Así, (h(W)) debe leerse como una heurística endógena de control, no como una métrica epistemológica fuerte. Esta formulación protege mejor la tesis: el valor de CogMate no depende de que (h(W)) sea teóricamente óptima, sino de que el ciclo esté orientado por propiedades explícitas del estado en lugar de depender únicamente de la autopercepción generativa del modelo.

## 3.9. Sufficiency(W): condición interna verificable de cierre

Junto a la heurística, CogMate define una condición de suficiencia:

[
Sufficiency(W) \in {true, false}
]

Su función no es orientar el siguiente paso, sino decidir si el estado actual autoriza el cierre. Esta distinción es esencial: (h(W)) ordena la búsqueda; `Sufficiency(W)` habilita o bloquea `CommitAnswer`.

Conviene evitar aquí la expresión “terminación formal” en sentido fuerte. CogMate no demuestra que toda deliberación termine para cualquier entrada, ni que el sistema sea completo, ni que alcance necesariamente una respuesta óptima. Lo que sí proporciona es una **condición interna y verificable de parada**: el sistema puede comprobar si el workbench satisface los requisitos mínimos para comprometer una respuesta.

Una formulación razonable de `Sufficiency(W)` incluye las siguientes condiciones:

[
Sufficiency(W) =
RootQuestion(W)
\land Answered(RootQuestion)
\land SupportedHypothesis(W)
\land \neg BlockingGap(W)
\land \neg CriticalConflict(W)
\land \neg UnresolvedChallengedWarrant(W)
\land Inv(W)
]

En términos menos formales, el sistema puede cerrar si existe una pregunta raíz, si dicha pregunta está funcionalmente respondida, si hay al menos una hipótesis suficientemente soportada, si no quedan gaps bloqueantes, si no hay conflictos críticos activos y si el estado respeta los invariantes estructurales.

La implementación incorpora esta idea mediante un evaluador de suficiencia y mediante el filtrado de operadores que requieren suficiencia antes de poder ejecutarse. El `CandidateSelector` comprueba explícitamente si un operador marcado como dependiente de suficiencia puede ser considerado candidato. 

Por tanto, el cierre en CogMate no depende únicamente de que el LLM “decida responder”. Depende de una propiedad evaluada sobre el workbench. Esto no equivale a terminación formal en sentido matemático fuerte, pero sí representa una mejora arquitectónica: el sistema dispone de un criterio interno, explícito y auditable para comprometer una respuesta.

## 3.10. Revisión y retractación: una forma acotada de corrección no acumulativa

Una crítica razonable sería afirmar que CogMate no implementa una lógica no monótona completa. Esa crítica debe aceptarse. La arquitectura no formaliza una semántica de modelos preferentes, circunscripción, lógica default ni argumentación derrotabile completa. Por tanto, sería excesivo afirmar que CogMate “resuelve” el razonamiento no monótono.

Lo que sí incorpora son **mecanismos operativos de revisión y retractación**. La diferencia es importante. CogMate permite que nueva información altere compromisos previos porque el estado no es puramente acumulativo. Una hipótesis puede pasar de abierta a soportada, de soportada a desafiada, de desafiada a retractada o de abierta a refutada. Un conflicto puede activarse, resolverse o aceptarse. Un supuesto puede ser desafiado o retractado. Un warrant puede quedar cuestionado por un conflicto.

Estos mecanismos están soportados por tres elementos:

1. estados explícitos en el registro epistémico;
2. efectos de transición sobre conceptos existentes;
3. el operador `Reconsider`, activado por conflictos activos o supuestos desafiados. 

La propiedad relevante no es, por tanto, “corrección no monótona” en sentido fuerte, sino **capacidad de revisión estructurada**. CogMate no solo añade nueva información al grafo; puede modificar el estatus epistémico de información previa. Esto basta para sostener una afirmación más prudente y defendible: la arquitectura introduce mecanismos explícitos de revisión y retractación que evitan que la deliberación sea meramente acumulativa.

## 3.11. El ciclo completo de deliberación

Integrando los elementos anteriores, el ciclo de CogMate puede describirse así.

Primero, el sistema recibe una entrada del usuario y crea o actualiza el contexto deliberativo. El workbench se inicializa como espacio separado de razonamiento activo. El mensaje del usuario queda registrado como entrada del episodio.

Segundo, el planificador construye una vista del estado actual. Evalúa precondiciones, calcula señales heurísticas, comprueba suficiencia y obtiene el conjunto de operadores candidatos.

Tercero, una política heurística selecciona el operador más adecuado entre los candidatos. La decisión no depende únicamente del LLM, sino de la estructura del workbench, del historial reciente y de los efectos esperados de cada operador.

Cuarto, el operador seleccionado prepara una tarea situada para el LLM o para una herramienta. El resultado no se interpreta como respuesta final inmediata, sino como propuesta de efectos epistémicos.

Quinto, el `SemanticExecutor` y el compilador de propuestas convierten la salida en un patch sobre el grafo, validan tipos, relaciones, estados, referencias e invariantes, y aplican la mutación si resulta aceptable.

Sexto, el sistema reconstruye el snapshot del workbench y vuelve a planificar. Si hay gaps, conflictos o hipótesis insuficientemente soportadas, continúa el ciclo. Si el estado satisface la condición de suficiencia, `CommitAnswer` queda habilitado y la respuesta final se compromete en World.

La implementación del motor simbólico sigue precisamente este patrón: inicializa sesión y grafos, limpia el workbench, registra el mensaje, construye snapshots, planifica, ejecuta operadores, registra deltas epistémicos, detecta invariantes y finaliza cuando `CommitAnswer` produce la respuesta. 

Este ciclo evita dos extremos. Por un lado, evita el cierre puramente generativo, donde el modelo responde porque textualmente parece haber terminado. Por otro lado, evita una deliberación sin criterio de parada. CogMate no demuestra terminación universal, pero sí proporciona un mecanismo explícito de control: cada paso debe estar autorizado por el estado y el cierre debe estar justificado por una condición interna de suficiencia.

---

# Cierre del capítulo: propiedades arquitectónicas resultantes

Los tres pilares descritos forman una arquitectura unificada. El workbench proporciona el estado; la interfaz neural-simbólica regula la relación entre generación y control; y el ciclo de operadores transforma el estado hasta alcanzar una condición interna de cierre o fallar de forma explícita.

De esta combinación emergen cuatro propiedades.

La primera es la **separación de autoridad**. El LLM genera propuestas, pero no posee autoridad directa sobre el estado deliberativo. El sistema simbólico decide qué operadores son aplicables, qué efectos son válidos y cuándo puede cerrarse la deliberación.

La segunda es la **auditabilidad estructural**. La deliberación puede inspeccionarse más allá de la respuesta final. Es posible reconstruir qué preguntas se abrieron, qué hipótesis se propusieron, qué evidencias se añadieron, qué warrants conectaron evidencia e hipótesis, qué gaps bloquearon el cierre y qué conflictos exigieron revisión.

La tercera es la **revisión estructurada de compromisos**. CogMate no implementa una lógica no monótona completa, pero sí evita un razonamiento meramente acumulativo. La arquitectura permite desafiar, retractar, refutar o resolver elementos del workbench mediante transiciones explícitas.

La cuarta es el **cierre verificable por suficiencia**. CogMate no prueba terminación formal en sentido fuerte, pero sí desplaza el cierre desde una decisión textual del modelo hacia una condición evaluable sobre el estado. La respuesta final se compromete cuando el workbench satisface los criterios internos definidos por la arquitectura.

Estas propiedades preparan el terreno para el capítulo siguiente. El capítulo 4 no deberá limitarse a mostrar una ejecución del sistema, sino analizar si estas propiedades aparecen efectivamente en una traza concreta: si el estado se externaliza, si los operadores transforman el grafo, si las propuestas se validan, si existen mecanismos reales de revisión y si el cierre se produce por suficiencia y no por mera finalización textual del LLM.
