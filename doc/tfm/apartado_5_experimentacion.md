A continuación te dejo una versión reescrita del **Capítulo 5**. He corregido el problema de codificación, he suavizado expresiones demasiado defensivas, he reforzado el tono académico y he alineado el capítulo con el planteamiento de los capítulos anteriores. También he evitado afirmaciones excesivas como “demuestra” cuando el capítulo trabaja con una única ejecución de referencia.

---

# Capítulo 5. Evaluación experimental

## 5.1. Objetivos y enfoque de la evaluación

El capítulo anterior mostró que las propiedades arquitectónicas defendidas para CogMate —separación de roles, auditabilidad del estado deliberativo, revisión estructurada y cierre por suficiencia verificable— son observables en una ejecución concreta del sistema. El objetivo del presente capítulo es distinto. Ya no se trata únicamente de mostrar que CogMate realiza en ejecución los elementos definidos en el diseño, sino de analizar qué diferencia introduce esa arquitectura frente a un agente LLM convencional sometido a una tarea comparable.

La evaluación se plantea, por tanto, como una comparación entre dos formas de organizar la deliberación. Por un lado, CogMate externaliza el estado epistémico en un workbench simbólico, lo transforma mediante operadores y condiciona el cierre a una propiedad verificable del grafo. Por otro lado, el baseline experimental representa el paradigma habitual de agentes basados en LLM: un modelo orquestador que decide qué herramienta invocar, conserva el historial de interacción como estado principal y termina cuando considera que dispone de información suficiente para responder.

Esta comparación exige una aclaración metodológica. La evaluación de CogMate no se formula como un benchmark general de calidad de respuesta, precisión o completitud. Ese planteamiento no sería adecuado para la hipótesis de esta tesis. La contribución principal de CogMate no consiste en afirmar que el sistema produce siempre mejores respuestas finales que un agente convencional, sino en defender que produce una forma de deliberación arquitectónicamente distinta: más explícita, más inspeccionable y más condicionada por el estado.

Por ello, la unidad de análisis no es únicamente la respuesta final, sino la trayectoria completa de ejecución: qué operadores se ejecutan, en qué orden, sobre qué estado, con qué efectos, qué información queda disponible para pasos posteriores y bajo qué condición se autoriza el cierre. La pregunta central del capítulo no es “¿qué sistema responde mejor?”, sino “¿qué sistema representa y gobierna de forma más explícita su propio proceso deliberativo?”.

Este enfoque es coherente con la naturaleza del trabajo. Los capítulos 1 y 2 formularon el problema como una carencia de estado deliberativo explícito en los agentes LLM contemporáneos. El capítulo 3 propuso una arquitectura para responder a esa carencia. El capítulo 4 mostró una realización concreta de esa arquitectura. El presente capítulo analiza si, ante una tarea deliberativa compartida, las diferencias entre CogMate y un agente convencional aparecen efectivamente en la estructura del proceso.

Para ello se diseñó un baseline denominado **B1**, construido con el mismo modelo base, acceso a la misma herramienta de búsqueda y un vocabulario deliberativo equivalente. Esta decisión es importante: el objetivo no es comparar CogMate contra un agente deliberadamente débil, sino contra una arquitectura convencional reforzada con instrucciones explícitas para razonar en términos de hipótesis, evidencias, warrants, gaps y conflictos. De este modo, la comparación se centra en la diferencia esencial: estado simbólico externo verificable frente a estado implícito en el historial textual.

---

## 5.2. El baseline B1: diseño e intención experimental

### 5.2.1. Criterios de diseño

El baseline B1 fue diseñado con tres criterios principales.

El primero es la **representatividad**. B1 debía reflejar una arquitectura agentiva habitual en sistemas LLM actuales: un modelo orquestador recibe el historial de mensajes, decide qué herramienta invocar, observa el resultado y repite el ciclo hasta producir una respuesta final. Esta estructura representa adecuadamente el paradigma dominante de agentes basados en tool use y control textual del flujo.

El segundo criterio es la **paridad de recursos**. B1 utiliza el mismo modelo base que CogMate, tiene acceso a la misma herramienta de búsqueda externa y dispone de un presupuesto de pasos comparable. De este modo, la diferencia observada no puede atribuirse simplemente a que un sistema tenga mejores capacidades neuronales o más recursos externos.

El tercer criterio es la **paridad de vocabulario deliberativo**. El prompt de sistema de B1 pide explícitamente al modelo que estructure su razonamiento en términos similares a los de CogMate: preguntas, hipótesis, evidencias, warrants, gaps y conflictos. Esta decisión evita una comparación trivial. No se pretende mostrar que un agente con vocabulario epistémico produce más estructura que un agente sin él. Lo que se quiere analizar es algo más preciso: si el uso textual de ese vocabulario basta para generar una deliberación estructurada o si, por el contrario, hace falta un sustrato simbólico externo que preserve identidad, relaciones, estados y condiciones de cierre.

La hipótesis experimental es, por tanto, la siguiente: incluso cuando el baseline recibe instrucciones explícitas para deliberar con el mismo vocabulario conceptual, la ausencia de un workbench simbólico producirá diferencias observables en auditabilidad, coherencia referencial, revisión de compromisos y cierre por suficiencia.

### 5.2.2. Arquitectura implementada

B1 se implementó sobre LangGraph, siguiendo una estructura mínima de agente con herramientas. El grafo contiene tres elementos principales: un nodo LLM, un nodo de herramientas y una lógica condicional de continuación o cierre.

El nodo LLM recibe el historial completo de mensajes y decide si debe invocar una herramienta o finalizar. El nodo de herramientas ejecuta la llamada seleccionada y añade el resultado al historial como un nuevo mensaje. El ciclo se repite hasta que el modelo invoca la herramienta de cierre o hasta que se alcanza un límite de pasos.

Para facilitar la comparación, B1 expone al modelo cinco herramientas que reproducen los operadores principales de CogMate:

```text
frame_question
probe_target
synthesize_state
reconsider_state
commit_answer
```

Cada herramienta ejecuta internamente una función equivalente a la empleada por el operador homólogo en CogMate. En particular, `probe_target` utiliza la misma herramienta de búsqueda externa que CogMate. Así, el núcleo neuronal disponible para ambos sistemas es sustancialmente equivalente. La diferencia no está en las funciones semánticas que pueden ejecutarse, sino en la arquitectura que decide cuándo ejecutarlas, cómo conserva sus resultados y cómo los pone a disposición de pasos posteriores.

El estado de B1 se reduce a un objeto con cinco campos principales: lista de mensajes, contador de pasos, respuesta final, razón de terminación y error, si lo hubiera. No existe workbench, no existe grafo RDF, no existen consultas SPARQL, no hay invariantes estructurales ni condición simbólica de suficiencia. Los artefactos epistémicos producidos por las herramientas existen únicamente como contenido textual dentro del historial.

La diferencia con CogMate puede formularse con precisión. En B1, la continuidad deliberativa depende de que el LLM orquestador lea correctamente el historial, identifique los artefactos relevantes y los pase como argumentos a las herramientas posteriores. En CogMate, esa continuidad no depende de la atención textual del modelo: las preguntas, hipótesis, evidencias, warrants, gaps y conflictos existen como nodos identificables en el workbench, y los operadores los recuperan mediante consultas sobre el estado.

### 5.2.3. Primer comportamiento observado: cierre prematuro

Durante las primeras pruebas, B1 mostró un comportamiento especialmente relevante. Ante la misma pregunta de referencia, el agente respondió en un único paso: invocó directamente `commit_answer` sin realizar búsqueda externa, sin sintetizar evidencia y sin revisar conflictos.

La respuesta producida era coherente en términos discursivos. Sin embargo, desde el punto de vista de esta tesis, el comportamiento revelaba una limitación estructural: el sistema podía cerrar la deliberación porque el LLM tenía autoridad directa para decidir cuándo responder. No existía ninguna condición interna que exigiera evidencia adquirida durante la ejecución, hipótesis soportadas o ausencia de conflictos críticos.

Este resultado no debe interpretarse como un error accidental de implementación. Es una consecuencia natural de una arquitectura en la que el cierre depende de la decisión textual del modelo. Si el modelo considera que puede responder con su conocimiento previo, no hay ningún componente externo que le impida hacerlo.

CogMate no puede comportarse de ese modo. En su arquitectura, `CommitAnswer` solo es elegible cuando `Sufficiency(W)` es verdadera. Esto obliga a que el workbench contenga una configuración mínima: pregunta raíz, hipótesis soportada, evidencia incorporada, ausencia de gaps bloqueantes, ausencia de conflictos críticos activos y respeto de invariantes. La arquitectura impide terminar sin haber producido un estado deliberativo suficiente.

Para hacer la comparación más informativa, la versión definitiva de B1 incorporó instrucciones adicionales en el prompt de sistema. En particular, se desincentivó invocar `commit_answer` antes de haber ejecutado al menos un ciclo de exploración y síntesis. Esta restricción no equivale a una condición simbólica de suficiencia; sigue siendo una instrucción textual que el modelo debe obedecer. No obstante, permite evitar cierres triviales y observar con mayor claridad cómo se comporta B1 cuando intenta sostener una trayectoria deliberativa más larga.

Este ajuste es metodológicamente relevante. Cada restricción añadida al baseline para aproximarlo a CogMate reproduce, en forma textual, una función que en CogMate está implementada arquitectónicamente. La comparación final no enfrenta un agente ingenuo contra un sistema estructurado, sino un agente convencional cuidadosamente instruido contra un sistema que convierte esas instrucciones en estado, operadores e invariantes.

---

## 5.3. Métricas de evaluación

La comparación entre CogMate y B1 se organiza en torno a cuatro propiedades deliberativas. Estas métricas no buscan producir una puntuación única de rendimiento, sino examinar si cada propiedad aparece de manera estructural, contingente o ausente en cada sistema.

### 5.3.1. Auditabilidad epistémica

La auditabilidad epistémica mide si el estado deliberativo del sistema puede inspeccionarse más allá de la respuesta final.

Un sistema satisface esta propiedad de manera estructural si permite responder a preguntas como las siguientes:

```text
¿Qué hipótesis están activas?
¿Qué evidencias soportan cada hipótesis?
¿Qué warrant conecta una evidencia con una hipótesis?
¿Qué conflictos permanecen abiertos?
¿Qué gaps bloquean el cierre?
¿Qué supuestos sostienen la conclusión?
```

En CogMate, estas preguntas pueden formularse mediante consultas sobre el grafo RDF del workbench. En B1, en cambio, solo pueden responderse interpretando el historial textual de mensajes, si es que la información ha quedado preservada de forma legible.

La métrica operativa es la **cobertura epistémica estructural**: el número de conceptos del vocabulario deliberativo que aparecen como entidades tipadas, identificables y relacionadas en el estado final del sistema. Se consideran los siguientes conceptos: pregunta, subpregunta, hipótesis, evidencia, warrant, gap, conflicto y supuesto.

### 5.3.2. Coherencia referencial

La coherencia referencial mide si los artefactos creados en pasos tempranos de la deliberación permanecen accesibles y son utilizados por operadores posteriores.

En CogMate, una hipótesis creada por `Frame` obtiene una URI estable en el workbench. Cuando `Probe` incorpora evidencia, esta queda enlazada a la misma hipótesis. Cuando `Synthesize` actualiza su estado, la transición se aplica sobre el mismo nodo. Cuando `Reconsider` revisa un conflicto, la modificación queda vinculada a los mismos objetos.

En B1, esa continuidad depende del LLM orquestador. El modelo debe recordar, a partir del historial, qué hipótesis fueron creadas, qué identificadores recibieron, qué evidencias se asociaron a ellas y qué debe pasar como argumento a la siguiente herramienta. La arquitectura no impone esa continuidad.

La métrica operativa es el porcentaje de hipótesis creadas en el frame inicial que llegan a `commit_answer` con al menos una evidencia y un warrant asociados. Una llamada final a `commit_answer` sin hipótesis, warrants ni conflictos indica una ruptura referencial completa.

### 5.3.3. Revisión estructurada de compromisos

La revisión estructurada mide si el sistema puede modificar compromisos previos a la luz de nueva evidencia o de conflictos detectados, y si esa modificación queda representada explícitamente.

En CogMate, una hipótesis puede cambiar de estado a lo largo de la deliberación: de `Open` a `Supported`, de `Open` a `Uncertain`, de `Uncertain` a `Refuted` o de `Refuted` a `Retracted`. Estas transiciones quedan registradas sobre el nodo correspondiente y pueden vincularse a evidencias, conflictos o warrants.

En B1, una revisión equivalente exige que el LLM reconozca en el historial que un compromiso previo debe modificarse y que invoque `reconsider_state` con los argumentos adecuados. Si esos argumentos no se conservan como objetos formales, la revisión solo puede aparecer como texto, no como transición verificable de estado.

La métrica operativa es la **tasa de retractación verificable**: número de hipótesis que experimentan una transición negativa trazable —por ejemplo, de incierta a refutada o de refutada a retractada— vinculada a evidencia o conflicto explícito.

### 5.3.4. Cierre por suficiencia

El cierre por suficiencia mide si la terminación de la deliberación depende de una condición interna evaluada sobre el estado o de una decisión del modelo.

En CogMate, `CommitAnswer` solo puede ejecutarse cuando `Sufficiency(W)` es verdadera. Esta condición evalúa propiedades del workbench: existencia de pregunta raíz, hipótesis soportada, ausencia de gaps bloqueantes, ausencia de conflictos críticos activos y respeto de invariantes estructurales.

En B1, el modelo decide cuándo invocar `commit_answer` a partir del historial textual. Aunque el prompt pueda recomendar no cerrar demasiado pronto, la arquitectura no verifica una condición simbólica de suficiencia.

La métrica operativa es binaria por ejecución: el sistema termina por condición interna verificable o termina por decisión del modelo, límite de pasos o error.

---

## 5.4. Resultados sobre la ejecución de referencia

La ejecución de referencia utiliza la misma pregunta en ambos sistemas:

> ¿Qué es mejor en este contexto, una hipoteca a tipo fijo o a tipo variable?

La elección de esta pregunta es adecuada para la evaluación porque tiene naturaleza comparativa, admite evidencia potencialmente conflictiva y puede requerir matices en función de las condiciones del prestatario y del entorno de tipos de interés. No se trata de una pregunta puramente factual ni de una consulta cuya respuesta pueda resolverse con una única recuperación de información.

### 5.4.1. Secuencias de operadores

Las secuencias observadas fueron las siguientes:

```text
CogMate:
Frame → Probe → Synthesize → Reconsider → Probe → Synthesize → Reconsider → CommitAnswer

B1:
frame → probe → synthesize → probe → synthesize → probe → synthesize → reconsider → commit
```

A primera vista, ambas trayectorias son similares. Los dos sistemas ejecutan operaciones de encuadre, exploración, síntesis, reconsideración y cierre. Esta similitud superficial es útil para el análisis, porque permite mostrar que la diferencia entre ambos sistemas no reside simplemente en qué nombres de operadores aparecen en la traza, sino en el tipo de estado que esos operadores transforman.

En CogMate, cada operador actúa sobre el workbench y produce mutaciones verificables. En B1, cada herramienta produce contenido textual que se añade al historial, pero que no queda convertido en un objeto epistémico persistente ni consultable por el sistema.

### 5.4.2. Auditabilidad epistémica

En CogMate, el estado final contiene una estructura epistémica explícita. La ejecución deja en el workbench una pregunta raíz, varias subpreguntas, hipótesis con estado y confianza, evidencias enlazadas a hipótesis, warrants que conectan evidencia e hipótesis, gaps con criticidad y conflictos con resolución. Todos estos elementos son entidades tipadas del grafo y pueden consultarse mediante SPARQL.

Esto permite reconstruir la deliberación en varios niveles. Se puede consultar qué hipótesis fueron consideradas, qué evidencias las apoyaron o contradijeron, qué warrants justificaron esas conexiones, qué gaps impidieron inicialmente el cierre y qué conflictos fueron resueltos antes de comprometer la respuesta final.

En B1, el estado final está formado por una secuencia de mensajes: un mensaje del usuario, mensajes del modelo y mensajes de herramientas. Los artefactos epistémicos existen, en el mejor de los casos, como fragmentos JSON o texto dentro de esos mensajes. No son objetos independientes del estado del sistema. No tienen identidad estable fuera del historial. No pueden ser consultados mediante un lenguaje estructurado. Tampoco existe una relación formal entre la respuesta final y las evidencias o warrants producidos en pasos anteriores.

Por tanto, la cobertura epistémica estructural es completa en CogMate respecto a los conceptos utilizados durante la ejecución. En B1, la cobertura estructural es nula: el vocabulario deliberativo aparece como texto, pero no como estado.

### 5.4.3. Coherencia referencial

La diferencia más clara entre ambos sistemas aparece en la coherencia referencial.

En CogMate, las hipótesis creadas por `Frame` son los mismos objetos que posteriormente reciben evidencia, son evaluados por `Synthesize`, revisados por `Reconsider` y finalmente considerados por `CommitAnswer`. La identidad de los artefactos está garantizada por el grafo. Una hipótesis no tiene que ser “recordada” por el modelo: existe como nodo del workbench y puede recuperarse mediante consulta.

En B1, los logs muestran una ruptura referencial. Las llamadas sucesivas a `synthesize_state` reciben listas vacías de hipótesis. Aunque `frame_question` había creado hipótesis iniciales, el LLM orquestador no las reinyecta correctamente en las llamadas posteriores. Como consecuencia, los ciclos de síntesis no producen evaluaciones de hipótesis ni warrants asociados. La llamada final a `commit_answer` recibe también listas vacías de hipótesis, warrants, conflictos, gaps y supuestos.

El resultado es que B1 mantiene la apariencia de una deliberación por operadores, pero pierde los objetos sobre los que esa deliberación debería operar. El sistema ejecuta herramientas llamadas `probe`, `synthesize` y `reconsider`, pero no preserva de forma estructural aquello que esas herramientas producen.

En términos de la métrica definida, el porcentaje de hipótesis del frame inicial que llegan a `commit_answer` con evidencia y warrant asociados es cero en B1. En CogMate, por el contrario, la coherencia referencial está garantizada por construcción.

### 5.4.4. Revisión estructurada de compromisos

En CogMate, la ejecución muestra una revisión efectiva de compromisos. Una de las hipótesis iniciales —la posibilidad de que una hipoteca a tipo variable sea más ventajosa si los tipos de interés descienden— pasa por distintos estados a lo largo del proceso. Inicialmente se formula como hipótesis abierta. Tras la incorporación y síntesis de evidencia, queda debilitada. Posteriormente, al resolverse el conflicto con la hipótesis favorable a la hipoteca fija, es refutada o retractada.

Esta transición no queda únicamente expresada en lenguaje natural. Se registra como cambio de estado sobre un nodo del grafo, con evidencia contradictoria asociada y conflicto resuelto. La revisión es, por tanto, verificable.

En B1, el operador `reconsider_state` llega a ejecutarse, pero recibe un estado vacío: no hay hipótesis, no hay conflictos y no hay warrants que revisar. El resultado es una reconsideración formalmente vacía. El sistema invoca una herramienta de reconsideración, pero no dispone de objetos epistémicos sobre los que aplicarla. La revisión no se produce como transición de estado, sino, en el mejor de los casos, como una posibilidad textual no materializada.

La diferencia es importante. No basta con que un agente tenga una herramienta llamada `reconsider_state`. Para que exista revisión estructurada, debe haber compromisos identificables que puedan cambiar de estado y razones explícitas que justifiquen ese cambio. CogMate proporciona esa infraestructura; B1 no.

### 5.4.5. Cierre por suficiencia

En CogMate, el cierre se produce cuando el planificador determina que ninguna condición de suficiencia falla. Los pasos previos registran razones específicas por las que el sistema todavía no podía cerrar: ausencia de respuesta disponible, conflictos críticos no resueltos o estado insuficiente. `CommitAnswer` solo aparece como operador elegible cuando esas condiciones han dejado de fallar.

Esto permite auditar no solo que el sistema terminó, sino por qué no terminó antes. La terminación es consecuencia de una propiedad evaluada sobre el workbench.

En B1, la razón de terminación es la invocación de `commit_answer` por parte del LLM. El log no contiene una condición simbólica equivalente a `Sufficiency(W)`. El modelo decide cerrar tras varios ciclos de exploración y síntesis, pero esa decisión no está respaldada por una comprobación externa sobre hipótesis soportadas, conflictos resueltos o gaps bloqueantes.

La diferencia puede resumirse así: en CogMate, el cierre es una transición autorizada por el estado; en B1, el cierre es una decisión generativa del modelo. Ambas formas pueden producir una respuesta razonable, pero solo la primera ofrece una condición de parada explícita e inspeccionable.

---

## 5.5. Análisis cualitativo de las trazas

### 5.5.1. El ciclo aparente de B1

La secuencia de B1 tiene apariencia deliberativa: el sistema encuadra la pregunta, explora información, sintetiza, vuelve a explorar, vuelve a sintetizar, reconsidera y finalmente responde. Sin embargo, el análisis de los argumentos pasados entre herramientas muestra que esta apariencia es engañosa.

Cada llamada a `synthesize_state` opera sobre un conjunto vacío de hipótesis. Por ello, los resultados de síntesis tienden a producir gaps genéricos, como falta de información actual de mercado o falta de datos sobre el perfil del prestatario. Estos gaps sugieren al LLM que debe seguir explorando, pero no quedan vinculados a hipótesis concretas ni a una estructura de bloqueo sobre el estado.

El resultado es un ciclo con forma externa de deliberación, pero sin acumulación estructural de estado. Cada herramienta produce texto útil, pero ese texto no transforma objetos epistémicos que la siguiente herramienta pueda recuperar. La trayectoria se mantiene por la capacidad del modelo para seguir el hilo conversacional, no por la existencia de un estado deliberativo formal.

Esta observación es central para la tesis. B1 muestra que el prompting puede inducir una retórica de deliberación, e incluso una secuencia de herramientas con nombres deliberativos. Pero esa secuencia no equivale necesariamente a una deliberación estructurada. Para que haya deliberación en el sentido defendido por este trabajo, los productos intermedios deben adquirir identidad, estado y relaciones persistentes.

### 5.5.2. El papel del conflicto en CogMate

En CogMate, la detección de conflictos modifica la trayectoria del sistema. Cuando el workbench contiene un conflicto activo, la heurística lo registra como un término relevante del estado y el planificador puede seleccionar `Reconsider`. La presencia de un conflicto no es una frase en un mensaje: es una entidad del grafo con estado, severidad y relaciones con hipótesis.

Esto produce una diferencia decisiva. En B1, el modelo podría reconocer textualmente que existe una tensión entre alternativas, pero no hay ninguna señal estructural que obligue a reconsiderar. En CogMate, el conflicto activo es una propiedad computable del estado. La selección de `Reconsider` no depende de que el modelo recuerde una observación previa, sino de que el planificador consulta el workbench y detecta una condición que bloquea o dificulta el cierre.

La comparación muestra así la diferencia entre planificación sobre texto y planificación sobre estado. En el primer caso, el modelo interpreta un historial. En el segundo, el sistema consulta una estructura explícita.

### 5.5.3. Diagnóstico de degradación semántica

La ejecución de CogMate también permite observar un tipo adicional de capacidad: el diagnóstico de degradación semántica. En uno de los pasos, el sistema detecta que nuevas fuentes recuperadas ya habían sido incorporadas previamente, emitiendo un diagnóstico de duplicidad o redundancia.

Este diagnóstico solo es posible porque las evidencias anteriores existen como nodos consultables del workbench, con atributos como fuente, contenido y relaciones con hipótesis. El sistema puede comparar una nueva evidencia candidata contra las evidencias ya registradas.

B1 no dispone de un mecanismo equivalente. Las evidencias recuperadas están contenidas en mensajes previos, pero no forman una colección consultable de objetos con identidad propia. El sistema puede, en principio, volver a leer el historial y reconocer redundancias, pero no existe una operación estructural que garantice esa detección.

Este punto ilustra una ventaja general del estado explícito: permite realizar diagnósticos internos sobre la deliberación. No solo permite almacenar resultados, sino también evaluar cobertura, redundancia, conflicto, soporte y suficiencia.

---

## 5.6. Coste operativo

La comparación también permite observar diferencias en coste operativo, aunque con cautela. Al tratarse de una única ejecución de referencia, no es posible extraer conclusiones generales sobre eficiencia relativa. Sin embargo, la traza sugiere una diferencia arquitectónica relevante.

En B1, el LLM cumple dos funciones: genera contenido semántico y decide la siguiente acción. En cada iteración, el modelo debe leer el historial, interpretar el estado implícito, seleccionar una herramienta y construir sus argumentos. Esto consume tokens y aumenta la longitud del contexto.

En CogMate, la selección de operadores la realiza el planificador simbólico. El LLM se invoca cuando un operador requiere generación semántica, pero no para decidir en cada paso qué operación es aplicable. La planificación, la consulta del estado, la comprobación de precondiciones y la evaluación de suficiencia se realizan sobre el workbench sin consumir tokens del modelo.

Esta diferencia no significa que CogMate sea automáticamente más eficiente. La capa simbólica introduce costes propios: consultas SPARQL, validación de patches, mantenimiento del grafo, comprobación de invariantes y serialización de estado. No obstante, esos costes son de naturaleza distinta. No dependen directamente del tamaño de la ventana de contexto ni requieren que el modelo relea toda la trayectoria deliberativa.

Por ello, la hipótesis razonable no es que CogMate sea siempre más barato, sino que externalizar el estado puede reducir el uso del LLM como mecanismo de memoria y control. En tareas largas, con muchas hipótesis y evidencias, esta diferencia podría ser significativa. Confirmarlo requeriría una evaluación sistemática sobre un conjunto más amplio de tareas.

---

## 5.7. Interpretación de los resultados

Los resultados de la ejecución de referencia permiten extraer una conclusión principal: la diferencia entre CogMate y B1 no reside en el vocabulario deliberativo ni en la disponibilidad de operadores, sino en la existencia de un estado epistémico externo que preserve identidad, relaciones y condiciones de cierre.

B1 dispone de herramientas con nombres equivalentes a los operadores de CogMate. También recibe instrucciones para razonar mediante hipótesis, evidencias, warrants, gaps y conflictos. Sin embargo, al no disponer de un workbench, esos elementos no se convierten en objetos estables del sistema. Aparecen como texto, se incorporan al historial y pueden ser olvidados, reinterpretados o no reinyectados por el LLM orquestador.

CogMate, en cambio, transforma esos mismos elementos en nodos y relaciones del grafo. La consecuencia es que los operadores posteriores no dependen únicamente de la memoria textual del modelo. Pueden consultar el estado, recuperar los objetos relevantes, modificar sus estados y verificar condiciones internas.

La comparación muestra, por tanto, que el prompting puede simular superficialmente una estructura deliberativa, pero no garantiza su persistencia. Un modelo puede hablar en términos de hipótesis y evidencias sin que el sistema tenga hipótesis y evidencias como objetos computacionales. CogMate convierte esa retórica deliberativa en una estructura operativa.

Esta conclusión es coherente con la hipótesis arquitectónica formulada en el capítulo 1: la deliberación de un agente LLM puede hacerse más auditable, revisable y controlable si se externaliza en un grafo simbólico epistémico y si la evolución de ese grafo se gobierna mediante operadores deliberativos.

---

## 5.8. Alcance y limitaciones de la evaluación

La evaluación presentada tiene un alcance limitado y debe interpretarse con prudencia.

La primera limitación es que se basa en una única ejecución de referencia. Una sola traza permite observar diferencias estructurales y analizar su origen arquitectónico, pero no permite formular conclusiones estadísticas sobre robustez, frecuencia o rendimiento medio. Para ello sería necesario ejecutar ambos sistemas sobre un conjunto amplio de tareas deliberativas.

La segunda limitación es que no se evalúa sistemáticamente la calidad final de las respuestas. En la ejecución analizada, ambos sistemas producen una respuesta razonable y sustancialmente alineada: recomiendan la hipoteca a tipo fijo bajo las condiciones consideradas. Esto refuerza la idea de que la diferencia principal no está necesariamente en el output inmediato, sino en el proceso que lo produce. Sin embargo, no permite afirmar que CogMate mejore de forma general la calidad de respuesta.

La tercera limitación es que el baseline B1 depende sensiblemente del prompt de sistema. Un prompt más restrictivo podría mejorar su comportamiento referencial, obligándole a pasar identificadores entre herramientas o a no cerrar sin evidencia. No obstante, esta observación no debilita necesariamente el argumento de la tesis. Al contrario, muestra que para aproximar B1 a CogMate es necesario añadir al prompt restricciones que en CogMate están implementadas como estructura de estado, precondiciones e invariantes.

La cuarta limitación es que las métricas utilizadas son principalmente estructurales. Miden auditabilidad, coherencia referencial, revisión y cierre, pero no capturan por sí solas utilidad, satisfacción del usuario, exactitud factual o robustez ante ruido. Estas dimensiones quedan fuera del alcance experimental inmediato y constituyen líneas naturales de ampliación.

---

## 5.9. Trabajo experimental futuro

El siguiente paso experimental consistiría en construir un conjunto de tareas deliberativas de referencia y ejecutar tanto CogMate como B1 sobre cada una de ellas. Dicho conjunto debería incluir, al menos, tres tipos de tareas.

El primer tipo serían tareas comparativas con evidencia potencialmente conflictiva, como la elección entre dos alternativas financieras, técnicas o estratégicas. Estas tareas permiten observar si el sistema representa hipótesis competidoras, incorpora evidencias a favor y en contra, y resuelve conflictos antes de cerrar.

El segundo tipo serían tareas con lagunas informativas bloqueantes. En ellas, el sistema debería reconocer que no puede responder responsablemente sin información adicional. Este tipo de tarea es especialmente relevante para evaluar si `Gap` funciona como objeto epistémico real o solo como etiqueta descriptiva.

El tercer tipo serían tareas con supuestos cuestionables en el enunciado. En estas, la respuesta adecuada requiere detectar que la pregunta contiene una premisa dudosa o incompleta. Son casos útiles para evaluar la función de `Assumption` y la capacidad de `Reconsider` para revisar compromisos iniciales.

Sobre ese conjunto podrían medirse de forma más sistemática las cuatro propiedades definidas en este capítulo: cobertura epistémica estructural, coherencia referencial, tasa de retractación verificable y cierre por suficiencia. También podría añadirse una evaluación externa de calidad de respuesta para estudiar si las propiedades estructurales de CogMate se traducen en ventajas prácticas en tareas donde la deliberación es más exigente.

---

## 5.10. Conclusión del capítulo

El presente capítulo ha comparado CogMate con un baseline agentivo convencional diseñado para operar con el mismo modelo, las mismas herramientas y un vocabulario deliberativo equivalente. La comparación no se ha planteado como un benchmark de calidad final de respuesta, sino como un análisis de propiedades deliberativas.

La ejecución de referencia muestra que ambos sistemas pueden producir una respuesta razonable. Sin embargo, lo hacen mediante procesos arquitectónicamente distintos. B1 conserva la deliberación en el historial textual y depende del LLM para mantener continuidad entre herramientas. CogMate externaliza la deliberación en un workbench simbólico, donde los artefactos epistémicos tienen identidad, relaciones, estados y condiciones de cierre.

Esta diferencia se manifiesta en cuatro resultados. Primero, CogMate ofrece auditabilidad estructural del proceso, mientras que B1 conserva únicamente una traza textual. Segundo, CogMate mantiene coherencia referencial entre hipótesis, evidencias y warrants, mientras que B1 puede perder esos objetos entre llamadas. Tercero, CogMate permite revisión verificable de compromisos, mientras que B1 puede ejecutar una reconsideración vacía si el estado no se preserva. Cuarto, CogMate cierra por suficiencia evaluada sobre el workbench, mientras que B1 cierra por decisión del modelo.

El alcance de estos resultados es limitado: no permiten afirmar superioridad empírica general ni mejor calidad media de respuesta. Sí permiten, en cambio, sostener la conclusión central de la evaluación: las propiedades defendidas por CogMate no emergen simplemente de pedir al LLM que razone con un vocabulario epistémico. Requieren una arquitectura que convierta ese vocabulario en estado. En ese sentido, la evaluación refuerza la tesis principal del trabajo: para que la deliberación de un agente LLM sea auditable, revisable y gobernable, el razonamiento debe adquirir forma explícita en una estructura externa al flujo textual del modelo.
