# Capítulo 3. Diseño arquitectónico de CogMate

Los capítulos anteriores han establecido el problema que motiva este trabajo. Los agentes basados en modelos de lenguaje han demostrado una capacidad creciente para actuar, usar herramientas, mantener contexto y resolver tareas complejas; sin embargo, esa competencia operativa no equivale necesariamente a deliberación explícita. En el sentido adoptado en esta tesis, deliberar exige algo más que producir texto razonado o encadenar acciones útiles: exige operar sobre un estado epistémico estructurado, revisable y susceptible de cierre.

Este capítulo presenta la arquitectura propuesta para responder a ese problema. CogMate parte de una decisión fundacional: **el estado de la deliberación no reside en el contexto textual del LLM, sino en un grafo simbólico explícito**. A partir de esa decisión se derivan tres pilares arquitectónicos.

El primer pilar es el **estado deliberativo estructurado**: un *workbench* RDF separado de la memoria persistente del sistema, en el que se representan preguntas, hipótesis, evidencias, justificaciones, lagunas, conflictos y supuestos. El segundo pilar es la **interfaz neural-simbólica bidireccional**: el LLM genera contenido epistémico provisional, pero no gobierna directamente el estado; el sistema simbólico selecciona operadores, valida propuestas y decide qué mutaciones pueden incorporarse al grafo. El tercer pilar es el **ciclo formal de control**: una gramática de operadores deliberativos transforma el workbench hasta que una condición de suficiencia autoriza el cierre.

La tesis arquitectónica que recorre el capítulo puede formularse así: CogMate no propone simplemente un agente con memoria, ni un LLM con herramientas, ni una capa simbólica explicativa añadida al final del proceso. Propone una arquitectura en la que la deliberación misma se convierte en un objeto de primera clase: explícito, consultable, transformable y verificable.

---

# Pilar I — Estado deliberativo estructurado

## 3.1. El workbench como estructura de estado

El primer pilar de CogMate es la externalización del estado deliberativo en una estructura explícita denominada **workbench**. Esta decisión responde directamente al problema formulado en los capítulos anteriores: si el razonamiento de un agente permanece absorbido por la ventana de contexto, los logs o la memoria textual, entonces resulta difícil inspeccionar qué hipótesis están activas, qué evidencias las soportan, qué conflictos impiden el cierre o bajo qué condiciones puede comprometerse una respuesta. El workbench se introduce precisamente para evitar esa disolución del razonamiento en el flujo textual.

El workbench es un grafo RDF que representa el estado activo de una deliberación concreta. Se distingue del grafo **World**, que contiene el conocimiento persistente o consolidado del sistema. Mientras que World almacena aquello que el agente está dispuesto a conservar más allá del episodio actual, el workbench contiene aquello que todavía está siendo evaluado, comparado, soportado, cuestionado o corregido. Esta separación es fundamental: World representa memoria consolidada; Workbench representa razonamiento en curso.

La distinción no es meramente técnica. No se trata solo de dividir datos entre dos contenedores, sino de separar dos tipos de compromiso epistémico. Una entidad presente en el workbench todavía forma parte de un proceso deliberativo abierto: puede ser reforzada, matizada, contradicha o retirada. Una entidad incorporada a World, en cambio, ha atravesado un proceso suficiente de estabilización y queda retenida como resultado comprometido. La arquitectura depende de no confundir estos dos niveles. Si todo se almacenara directamente en la memoria persistente, el sistema mezclaría hipótesis provisionales con conclusiones estabilizadas. Si todo permaneciera en el contexto del modelo, el razonamiento perdería independencia estructural y capacidad de inspección.

El ciclo de vida del workbench es acotado. Se inicializa al comienzo de una interacción o episodio deliberativo, se puebla mediante las operaciones del sistema y se cierra cuando la deliberación termina. Durante ese ciclo, aloja los objetos epistémicos activos: la pregunta raíz, posibles subpreguntas, hipótesis candidatas, evidencias disponibles, warrants inferenciales, lagunas informativas, conflictos, supuestos y pasos de ejecución. Por tanto, no funciona como una memoria acumulativa general, sino como un espacio transitorio de trabajo cognitivo.

La relevancia del workbench no reside únicamente en que sea un grafo RDF, sino en las propiedades arquitectónicas que esa decisión habilita. En primer lugar, permite **introspección simbólica**. El planificador no necesita reconstruir el estado de la deliberación interpretando texto libre, sino que puede consultar directamente una estructura tipada. En segundo lugar, permite **auditabilidad**. Las transformaciones relevantes del razonamiento no quedan encapsuladas en prompts y respuestas, sino que pueden registrarse como mutaciones trazables del grafo. En tercer lugar, permite **separación epistémica** entre lo provisional y lo comprometido. Finalmente, permite **terminación verificable**, porque el cierre puede definirse como un predicado sobre el propio estado representado.

Esta decisión conecta directamente con el argumento del capítulo anterior. Frente a agentes que conservan historia mediante contexto, logs o memoria vectorial, CogMate convierte el razonamiento en una estructura autónoma. El workbench no es simplemente “memoria”; es el soporte formal de la deliberación.

## 3.2. El vocabulario epistémico: conceptos mínimos para deliberar

Para que el workbench sea algo más que un grafo de datos, debe estar organizado mediante un vocabulario capaz de representar las unidades funcionales de una deliberación. CogMate adopta un conjunto acotado de conceptos epistémicos: **Question**, **SubQuestion**, **Hypothesis**, **Evidence**, **Warrant**, **Gap**, **Conflict** y **Assumption**.

La elección de este vocabulario no pretende agotar toda la riqueza de la argumentación humana. Tampoco busca reproducir de forma completa tradiciones filosóficas o lógicas como la teoría de la argumentación, la derrotabilidad o los modelos formales de creencias e intenciones. Su justificación es principalmente arquitectónica: cada concepto se introduce porque permite al sistema realizar una operación necesaria para deliberar. El vocabulario no describe simplemente el razonamiento; lo hace manipulable.

La **Question** constituye el foco de la deliberación. No es solo el texto inicial formulado por el usuario, sino la entidad que fija aquello que el sistema debe resolver. La pregunta raíz define el centro epistémico del episodio y, en última instancia, condiciona el criterio de cierre: no puede haber respuesta comprometida si la pregunta principal no ha sido funcionalmente abordada. La **SubQuestion** permite descomponer la pregunta raíz en componentes parciales, tratables de manera más granular. Gracias a ella, el sistema puede representar no solo si una cuestión está resuelta, sino qué aspectos de la cuestión han sido cubiertos y cuáles permanecen abiertos.

La **Hypothesis** representa una proposición candidata a responder total o parcialmente una pregunta. Es uno de los objetos centrales del workbench, porque porta el compromiso provisional del sistema. Una hipótesis puede estar abierta, soportada, incierta, contradicha, cuestionada, retractada o refutada. Su estado expresa la actitud epistémica del agente hacia una posible respuesta. Deliberar implica precisamente transformar esas actitudes a medida que se adquiere evidencia, se detectan conflictos o se revisan supuestos.

La **Evidence** representa cualquier dato, observación, documento, resultado de herramienta o enunciado que afecte a una hipótesis. Su función no es meramente acumulativa. Una evidencia modifica el estado deliberativo porque puede soportar una hipótesis, contradecir otra, resolver una laguna o activar un conflicto. En CogMate, la evidencia no se almacena como texto aislado, sino como objeto relacionado con las hipótesis a las que afecta.

El **Warrant** cumple una función inferencial. Conecta evidencia e hipótesis y hace explícito por qué una evidencia cuenta como soporte o contradicción de una determinada conclusión. Esta entidad es esencial porque evita que el sistema represente únicamente correlaciones superficiales entre datos y conclusiones. Al introducir warrants, CogMate puede distinguir entre “existe evidencia a favor” y “existe una justificación inferencial que explica por qué esa evidencia sostiene la hipótesis”. Además, un warrant puede ser desafiado, debilitado o invalidado, lo que abre la puerta a la revisión no monótona del razonamiento.

El **Gap** representa una carencia informativa estructurada. Su función es distinguir la incertidumbre difusa de una ausencia concreta que bloquea o limita la deliberación. El sistema no simplemente “no sabe”; sabe qué falta, qué hipótesis queda afectada por esa ausencia y hasta qué punto dicha carencia impide el cierre. Esta distinción es crucial para orientar la acción: un gap puede hacer que el sistema seleccione un operador de búsqueda o exploración en lugar de comprometer prematuramente una respuesta.

El **Conflict** representa una tensión explícita entre elementos del workbench. Puede surgir entre hipótesis incompatibles, entre evidencias contradictorias, entre un warrant y nueva información, o entre una conclusión provisional y un supuesto cuestionado. Su función es activar mecanismos de corrección. En lugar de dejar que las inconsistencias permanezcan implícitas en el texto o en el contexto del modelo, CogMate las reifica como objetos deliberativos sobre los que se puede actuar.

Finalmente, la **Assumption** representa un supuesto que sostiene una línea de razonamiento. Muchas inferencias dependen de condiciones implícitas: supuestos sobre el dominio, sobre la validez de una fuente, sobre la estabilidad de una relación causal o sobre la aplicabilidad de una regla. Al hacer explícitos esos supuestos, la arquitectura permite que puedan ser revisados, desafiados o derrotados por nueva evidencia.

Tomados en conjunto, estos conceptos forman un vocabulario mínimo pero funcionalmente completo para el tipo de deliberación que CogMate persigue. Permiten formular problemas, descomponerlos, proponer respuestas candidatas, adquirir soporte, justificar inferencias, detectar carencias, representar tensiones, revisar compromisos y cerrar. El resultado no es una simple taxonomía de clases, sino un **grafo epistémico activo**: una configuración mutable de entidades y relaciones que representa el estado vivo del razonamiento.

La importancia de este vocabulario se proyecta sobre el resto de la arquitectura. Solo porque el estado está organizado mediante conceptos con semántica funcional explícita puede el sistema definir operadores con precondiciones y efectos, calcular una heurística de distancia al cierre y verificar una condición de suficiencia. El vocabulario epistémico no es, por tanto, un añadido descriptivo al workbench; es aquello que lo convierte en un espacio deliberativo.

---

# Pilar II — Interfaz bidireccional neural-simbólica

## 3.3. El problema de la interfaz

Una vez externalizado el estado deliberativo en un grafo simbólico, aparece una cuestión arquitectónica decisiva: **cómo debe interactuar el LLM con ese estado**. Esta pregunta es central porque una mala respuesta anularía la separación que el workbench intenta introducir.

Si el LLM pudiera escribir libremente sobre el grafo, la integridad estructural del workbench quedaría subordinada a una fuente probabilística, no determinista y difícil de verificar. Si el modelo pudiera decidir autónomamente qué transformación aplicar en cada momento, el control del ciclo recaería precisamente en el componente cuya conducta se intenta gobernar. Y si pudiera leer el grafo como una memoria abierta e indiferenciada, el sistema volvería a depender de una relación laxa entre contexto textual y razonamiento.

Por ello, CogMate adopta una interfaz con **asimetría explícita de roles**. El LLM no es el soberano del estado. No decide por sí solo el ciclo, no muta directamente el grafo y no posee acceso irrestricto al workbench. Su función es generar contenido epistémico provisional en los momentos en que el sistema simbólico lo solicita. El motor simbólico, por su parte, no produce por sí solo contenido semántico rico, pero sí gobierna el marco de la deliberación: consulta el estado, selecciona operadores, define objetivos locales, prepara el contexto, valida la salida neuronal y decide qué efectos pueden incorporarse al workbench.

Esta separación de roles responde al posicionamiento neuro-simbólico defendido en el capítulo anterior. CogMate no sustituye el LLM por reglas simbólicas ni reduce el grafo a una memoria pasiva. El LLM aporta plasticidad semántica; el sistema simbólico aporta estructura, control y verificabilidad. La deliberación emerge de la interacción entre ambos, pero esa interacción está mediada por un protocolo. El modelo genera propuestas; el sistema decide si esas propuestas tienen forma, validez y lugar dentro del estado.

La interfaz tiene dos direcciones complementarias. En el flujo **neural→simbólico**, el LLM propone contenido epistémico que puede convertirse en mutaciones del grafo. En el flujo **simbólico→neural**, el estado simbólico orienta qué debe producir el LLM, bajo qué restricciones y con qué finalidad local. Esta bidireccionalidad impide concebir el sistema como una simple cadena de prompting. El workbench no es solo una memoria consultada por el modelo; es también la estructura que presiona, limita y dirige la generación.

## 3.4. Flujo neural→simbólico: propuesta, validación y grounding

En el flujo que va del componente neuronal al simbólico, el LLM actúa como generador de **propuestas epistémicas tipadas**. Ante un operador determinado y un estado concreto del workbench, el modelo puede proponer hipótesis, evidencias, warrants, gaps, conflictos, supuestos o transiciones de estado. Sin embargo, el objetivo no es que el modelo responda libremente, sino que produzca una salida compatible con un contrato estructurado.

En CogMate, esta salida adopta la forma de un `OperatorOutput` que contiene un `EpistemicPayload`. Este payload puede entenderse como un conjunto de efectos epistémicos: creación de entidades, enlaces entre entidades o transiciones de estado. Por ejemplo, una ejecución de `Frame` puede crear una pregunta raíz, varias subpreguntas e hipótesis iniciales. Una ejecución de `Synthesize` puede enlazar evidencias con hipótesis mediante warrants, actualizar la confianza de una hipótesis o crear un conflicto. Una ejecución de `Reconsider` puede retractar una hipótesis o resolver un conflicto.

La diferencia con un esquema puramente textual es decisiva. El LLM no devuelve simplemente “la respuesta” ni produce una explicación destinada a ser aceptada como tal. Devuelve una propuesta de modificación del estado deliberativo. Esa propuesta no tiene efecto directo hasta que el sistema simbólico la valida y la aplica. La autoridad sobre el estado permanece fuera del modelo.

En una formulación estricta, la salida del LLM puede concebirse como un patch atómico sobre el grafo. Este patch debe cumplir restricciones de tipo, respetar las relaciones permitidas por el vocabulario, no violar invariantes estructurales y ser coherente con el estado actual. Si la propuesta no satisface esas condiciones, puede ser rechazada, corregida o no aplicada. De este modo, la transición neural→simbólico no es una escritura directa, sino un proceso de **grounding controlado**.

La consecuencia conceptual es importante: el LLM no “piensa y escribe en la memoria”, sino que propone candidatos para el estado epistémico. Es el sistema simbólico quien decide si esos candidatos pasan a formar parte de la deliberación. Esta decisión aproxima CogMate a la lógica de los sistemas neuro-simbólicos y abductivos revisados en el capítulo anterior: el componente neuronal produce salidas tentativas; el componente simbólico las organiza, valida y hace operativas.

No obstante, CogMate desplaza ese patrón a un dominio específico. En lugar de convertir percepciones en símbolos perceptivos, convierte generación lingüística en contenido epistémico estructurado. El grounding no consiste en asociar una palabra a un objeto visual o una acción motora, sino en situar una propuesta del LLM dentro de una red de preguntas, hipótesis, evidencias y justificaciones. Esa es la particularidad de la arquitectura: el objeto de grounding es el razonamiento en curso.

## 3.5. Flujo simbólico→neural: presión abductiva del estado

La dirección inversa de la interfaz es igualmente importante. El sistema simbólico no se limita a recibir propuestas del LLM; también determina **cuándo**, **sobre qué** y **bajo qué restricciones** debe producirlas. Esta dirección es la que convierte la interacción en algo distinto de una conversación libre.

En cada iteración, el planificador consulta el estado actual del workbench. A partir de ese estado, identifica qué operadores son elegibles, qué objetivos epistémicos permanecen abiertos y qué carencias o tensiones impiden el cierre. Con esa información selecciona un operador y construye el contexto que recibirá el LLM. Este contexto incluye una serialización parcial y orientada del workbench, la identidad del operador activo, el objetivo local y las restricciones relevantes.

El modelo no recibe simplemente la historia completa de la interacción ni una instrucción genérica del tipo “razona sobre esto”. Recibe una tarea epistémica situada. Si el operador seleccionado es `Probe`, se le pide adquirir o formular evidencia relevante para un objetivo concreto. Si el operador es `Synthesize`, se le pide integrar evidencias y actualizar la estructura inferencial. Si el operador es `Reconsider`, se le pide revisar un conflicto, un supuesto o una hipótesis debilitada. La generación queda así sometida a una **presión funcional**.

Esta presión puede entenderse como una forma de abducción dinámica. El estado actual del workbench define una carencia, tensión o insuficiencia; el LLM propone una posible resolución; el sistema simbólico evalúa si esa resolución puede integrarse coherentemente. La abducción no aparece aquí como un acto único de generación de hipótesis, sino como un mecanismo recurrente de construcción y revisión de una base epistémica en curso.

La noción de presión abductiva es útil porque muestra que el workbench no es pasivo. No solo registra lo que el sistema ha producido; también determina qué tipo de producción necesita. Un gap bloqueante presiona hacia la búsqueda de evidencia. Un conflicto activo presiona hacia la reconsideración. Una hipótesis sin soporte suficiente presiona hacia la síntesis o el probing. Una pregunta suficientemente respondida presiona hacia el cierre. En todos los casos, el estado simbólico dirige la atención del componente neuronal.

Esta asimetría preserva la tesis central de CogMate: el LLM opera bajo estructura, no bajo libertad total. Su potencia semántica se aprovecha precisamente porque el sistema le proporciona un marco de producción específico. La deliberación no emerge de pedir al modelo que “piense mejor”, sino de situarlo dentro de un ciclo donde cada generación responde a una necesidad epistémica representada simbólicamente.

---

# Pilar III — Ciclo formal de control

## 3.6. Los operadores como gramática de transformaciones deliberativas

El tercer pilar de CogMate es el ciclo de control que gobierna la evolución del workbench. Si el primer pilar define dónde reside el estado y el segundo cómo interactúa el LLM con él, el tercero define **cómo cambia ese estado a lo largo del tiempo**.

El núcleo del ciclo son los **operadores deliberativos**. Un operador define una clase autorizada de transformación sobre el workbench. Esta restricción es fundamental: en CogMate no existe una mutación legítima del estado fuera del vocabulario operacional. Toda modificación significativa debe poder expresarse como efecto de un operador. Gracias a ello, la evolución del razonamiento no queda abierta a escrituras arbitrarias, sino encauzada por una gramática explícita de acciones epistémicas.

CogMate define cinco operadores principales: `Frame`, `Probe`, `Synthesize`, `Reconsider` y `CommitAnswer`. En conjunto, estos operadores cubren el ciclo funcional de una deliberación: iniciar, explorar, integrar, corregir y cerrar.

`Frame` transforma la entrada inicial del usuario en un estado epistémico de partida. Establece la pregunta raíz, puede descomponerla en subpreguntas, genera hipótesis candidatas y explicita supuestos iniciales. Sin este operador no hay todavía deliberación propiamente dicha, porque el sistema carece de un objeto estructurado sobre el que operar. `Frame` es el paso mediante el cual una petición lingüística se convierte en una configuración inicial del workbench.

`Probe` adquiere o formula evidencia para un objetivo epistémico que requiere mayor soporte. Su función es reducir el déficit informativo del estado. Puede dirigirse a una subpregunta con baja cobertura, a una hipótesis insuficientemente soportada o a un gap que bloquea el cierre. `Probe` no cierra por sí mismo la deliberación; aporta material para que otros operadores puedan integrarlo.

`Synthesize` integra la evidencia disponible en la estructura inferencial del workbench. No se limita a añadir datos, sino que produce organización: conecta evidencias con hipótesis, explicita warrants, actualiza niveles de confianza, identifica gaps y puede generar conflictos. Es el operador que convierte información dispersa en estado deliberativo coherente.

`Reconsider` implementa la dimensión no monótona del sistema. Cuando aparecen conflictos activos, supuestos cuestionados, warrants debilitados o hipótesis contradichas, este operador permite revisar compromisos previos. Puede retractar una hipótesis, debilitar un warrant, resolver un conflicto o reestructurar una línea de razonamiento. Su presencia es esencial para que CogMate no sea un sistema meramente acumulativo. Deliberar implica poder corregirse.

`CommitAnswer` es el operador de cierre. Su función no es seguir explorando ni reorganizar el workbench, sino comprometer una respuesta final y trasladar el resultado estabilizado al grafo World. A diferencia de los demás operadores, `CommitAnswer` está estrictamente condicionado por la suficiencia del estado. Solo puede ejecutarse cuando el workbench satisface las condiciones necesarias para cerrar.

Estos operadores garantizan tres propiedades. Primero, **cobertura funcional**: el sistema dispone de acciones para iniciar, explorar, integrar, revisar y cerrar. Segundo, **disciplina estructural**: toda transformación debe respetar tipos, relaciones, precondiciones e invariantes. Tercero, **control deliberativo**: la evolución del razonamiento depende del estado y no de una secuencia fija ni de la iniciativa irrestricta del LLM.

El resultado es una arquitectura en la que la deliberación puede entenderse como una trayectoria sobre un espacio de estados epistémicos. Cada operador transforma el workbench; cada transformación altera qué operadores serán elegibles después; y el ciclo continúa hasta que el estado alcanza suficiencia.

## 3.7. h(W): orientación heurística hacia el cierre

Para seleccionar operadores no basta con saber cuáles son formalmente posibles. En cada iteración puede haber varias acciones elegibles, y el sistema necesita una señal que oriente la trayectoria. CogMate introduce para ello una función heurística, denotada como **h(W)**, que evalúa el estado actual del workbench en términos de su distancia epistémica al cierre.

La función h(W) no mide la calidad externa de la respuesta ni pretende demostrar verdad objetiva. Su función es interna: ayudar al planificador a decidir qué operación resulta más adecuada dado el estado actual. Para ello, observa propiedades del workbench que indican insuficiencia deliberativa. Entre ellas pueden encontrarse preguntas abiertas, gaps bloqueantes, conflictos activos, warrants cuestionados, supuestos desafiados, hipótesis sin soporte suficiente o violaciones de invariantes. También puede considerar señales positivas, como hipótesis soportadas, preguntas respondidas o conflictos resueltos.

El valor de h(W) debe interpretarse como una señal de orientación, no como una magnitud teórica absoluta. La función no garantiza que el sistema siga una trayectoria óptima ni que alcance siempre la mejor respuesta posible. Sus pesos y términos son decisiones de diseño. Sin embargo, cumple una función arquitectónica importante: evita que el ciclo avance como una secuencia fija o como una cadena de decisiones opacas del LLM. La trayectoria se orienta por el propio estado.

En términos operativos, el planificador puede estimar qué operador producirá una mayor reducción esperada de h(W). Si el estado contiene una pregunta sin formular adecuadamente, `Frame` será prioritario. Si existen gaps bloqueantes, `Probe` puede tener mayor valor. Si hay evidencia sin integrar, `Synthesize` resulta más adecuado. Si hay conflictos activos o supuestos desafiados, `Reconsider` gana relevancia. Si h(W) indica que no quedan insuficiencias críticas y la condición de suficiencia se cumple, el sistema puede habilitar `CommitAnswer`.

La importancia conceptual de h(W) es que introduce una forma de orientación endógena. El sistema no avanza porque un guion externo le imponga una secuencia de pasos, sino porque el estado actual produce presión hacia ciertas transformaciones. La deliberación se convierte así en una dinámica guiada por la configuración del workbench.

Conviene subrayar sus límites. h(W) no es una teoría universal de la deliberación ni una garantía formal de optimalidad. Es una política heurística diseñada para hacer operacional una intuición: un estado con preguntas abiertas, conflictos críticos y gaps bloqueantes está más lejos del cierre que un estado con hipótesis soportadas, conflictos resueltos y pregunta raíz respondida. Esta limitación será importante en la discusión final, pero no debilita su función arquitectónica dentro del prototipo.

## 3.8. Sufficiency(W): condición verificable de terminación

Junto a la heurística de orientación, CogMate define una condición de suficiencia, denotada como **Sufficiency(W)**. A diferencia de h(W), que orienta la selección de operadores, Sufficiency(W) cumple una función booleana: determina si el estado actual del workbench autoriza el cierre de la deliberación.

Esta condición es una de las piezas más importantes de la arquitectura, porque responde a uno de los límites identificados en los capítulos anteriores. En muchos agentes LLM, el proceso termina cuando el modelo decide dejar de actuar, cuando no se producen nuevas llamadas a herramientas, cuando se alcanza un número máximo de pasos o cuando una política externa interrumpe la ejecución. En CogMate, en cambio, el cierre ideal depende de una propiedad verificable del estado.

Sufficiency(W) puede incorporar varias condiciones. Debe existir una pregunta raíz identificada; esa pregunta debe estar funcionalmente respondida; debe existir al menos una hipótesis suficientemente soportada; no deben permanecer gaps críticos que bloqueen dicha hipótesis; no deben existir conflictos críticos activos; los warrants relevantes no deben estar desafiados sin resolución; y el grafo no debe violar invariantes estructurales. En conjunto, estas condiciones definen una configuración epistémica mínima para comprometer una respuesta.

La suficiencia no equivale a certeza absoluta. Tampoco implica que la respuesta sea perfecta o que no existan posibles mejoras. Significa que, dadas las reglas de la arquitectura, el estado ha alcanzado un umbral razonable para cerrar. Esta distinción es importante: CogMate no pretende eliminar incertidumbre, sino hacer explícitas las condiciones bajo las cuales una respuesta puede ser comprometida.

La relación entre Sufficiency(W) y `CommitAnswer` es estricta. `CommitAnswer` solo puede ejecutarse cuando la condición de suficiencia se satisface. De este modo, la terminación deja de ser una decisión textual del modelo y pasa a ser una consecuencia del estado deliberativo. El sistema no concluye porque “parece” haber razonado suficiente, sino porque puede verificar que el workbench cumple las propiedades requeridas.

Esta condición refuerza además la separación entre Workbench y World. Mientras la suficiencia no se cumple, el resultado permanece en el espacio de razonamiento revisable. Cuando se cumple, `CommitAnswer` traslada la respuesta al grafo World como resultado estabilizado. El cierre no es solo parada del ciclo, sino transición entre dos niveles de compromiso epistémico: de la deliberación activa a la memoria consolidada.

## 3.9. El ciclo completo de deliberación

Integrando los elementos anteriores, el ciclo completo de CogMate puede describirse de la siguiente manera.

En primer lugar, el sistema recibe una entrada del usuario. Esa entrada se registra y activa el inicio de un episodio deliberativo. El workbench se inicializa como espacio de trabajo epistémico, separado del grafo World. A continuación, el planificador evalúa el estado disponible. Si no existe una pregunta raíz, `Frame` se convierte en el operador necesario para transformar la entrada textual en una estructura deliberativa inicial.

Una vez creado el estado inicial, el planificador consulta el workbench en cada iteración. El CandidateSelector filtra los operadores elegibles según sus precondiciones. La política de selección, orientada por h(W), elige el operador cuya ejecución parece más adecuada para reducir la insuficiencia epistémica. El sistema prepara entonces un contexto orientado para el LLM, que genera una propuesta estructurada. El SemanticExecutor valida esa propuesta, la convierte en efectos epistémicos y actualiza el grafo si cumple las restricciones correspondientes.

Tras cada actualización, el ciclo vuelve a evaluar el workbench. Si persisten preguntas abiertas, gaps, conflictos o hipótesis insuficientemente soportadas, se seleccionan nuevos operadores. Si aparecen tensiones, `Reconsider` puede revisar compromisos previos. Si hay evidencia no integrada, `Synthesize` organiza el estado. Si falta información, `Probe` busca nuevo soporte. La secuencia no está fijada de antemano; emerge de la configuración del workbench.

Cuando Sufficiency(W) se satisface, `CommitAnswer` queda habilitado. Este operador produce la respuesta final y la compromete en World. La deliberación concluye no porque se haya agotado un límite externo, sino porque el estado ha alcanzado una configuración suficiente. Así, el ciclo completo puede entenderse como una trayectoria desde una entrada lingüística inicial hasta una respuesta comprometida, mediada por un estado epistémico explícito.

Este ciclo impide dos comportamientos indeseables. Por un lado, impide el cierre prematuro: el agente no puede comprometer una respuesta mientras persistan condiciones críticas no resueltas. Por otro lado, evita una ejecución indefinida sin criterio: el sistema dispone de una condición de cierre y de una heurística orientadora. Entre ambos extremos, la deliberación queda gobernada por el estado, el vocabulario epistémico, la interfaz neural-simbólica y la gramática de operadores.

---

# Cierre del capítulo: propiedades emergentes de la arquitectura

Los tres pilares descritos no deben entenderse como mecanismos independientes. Forman una arquitectura unificada. El workbench proporciona el estado; la interfaz neural-simbólica regula la relación entre generación y control; el ciclo de operadores gobierna la transformación del estado hasta el cierre. De esta combinación emergen las propiedades que justifican CogMate como respuesta al problema formulado en los capítulos anteriores.

La primera propiedad es la **separación de roles**. El LLM genera propuestas epistémicas, pero no gobierna el ciclo ni posee autoridad directa sobre el estado. El motor simbólico controla el workbench, selecciona operadores, valida efectos y decide cuándo se cumplen las condiciones de cierre. Esta separación permite aprovechar la flexibilidad semántica del modelo sin delegarle la soberanía arquitectónica del razonamiento.

La segunda propiedad es la **auditabilidad**. Dado que el razonamiento se representa como un grafo explícito, el proceso puede inspeccionarse más allá de la respuesta final. Es posible reconstruir qué preguntas se formularon, qué hipótesis se consideraron, qué evidencias se incorporaron, qué warrants justificaron inferencias, qué gaps bloquearon el cierre y qué conflictos obligaron a reconsiderar. La traza deliberativa deja de ser exclusivamente narrativa y pasa a ser estructural.

La tercera propiedad es la **corrección no monótona**. CogMate no se limita a acumular información. Al representar conflictos, supuestos y warrants, y al disponer de un operador específico de reconsideración, puede revisar compromisos previos cuando el estado lo exige. Una hipótesis puede ser debilitada, retractada o refutada; un warrant puede ser cuestionado; un conflicto puede resolverse mediante reorganización del estado. Esta capacidad es esencial para una deliberación genuina.

La cuarta propiedad es la **terminación verificable**. La respuesta final no depende únicamente de que el modelo decida detenerse ni de un límite externo de pasos. Depende de Sufficiency(W), una condición evaluada sobre el workbench. `CommitAnswer` solo puede ejecutarse cuando el estado satisface los requisitos mínimos de cierre. La terminación se convierte así en una propiedad del estado deliberativo, no en una impresión generativa.

Estas propiedades anticipan el papel del capítulo siguiente. El capítulo 4 no se limitará a mostrar una ejecución del sistema como demostración técnica, sino que analizará si las propiedades formuladas aquí aparecen efectivamente en una traza concreta. La pregunta ya no será solo cómo está diseñada la arquitectura, sino si su ejecución produce un estado explícito, transformaciones auditables, revisión de compromisos y cierre por suficiencia.
