# Capítulo 1. Introducción

## 1.1. De los modelos generativos a los agentes que actúan

La aparición de los grandes modelos de lenguaje ha transformado de manera profunda la forma en que se diseñan los sistemas de inteligencia artificial. En sus primeras aplicaciones masivas, estos modelos se entendían principalmente como sistemas generativos: recibían una instrucción en lenguaje natural y producían una respuesta textual. Sin embargo, la evolución reciente del campo ha desplazado progresivamente el centro de interés desde el modelo aislado hacia el agente construido alrededor de él. El modelo ya no se limita a responder; puede formar parte de un sistema capaz de usar herramientas, consultar fuentes externas, ejecutar acciones, interactuar con un entorno digital, revisar resultados intermedios y continuar trabajando hasta alcanzar un objetivo.

Este giro agentivo es especialmente visible en el ámbito de la ingeniería de software. Herramientas como Claude Code, Codex o  sistemas similares ya no funcionan únicamente como asistentes de autocompletado o generadores de fragmentos de código. Su comportamiento se aproxima más al de un agente operativo: leen repositorios, modifican archivos, ejecutan comandos, inspeccionan errores, llaman herramientas externas y repiten el ciclo hasta resolver una tarea. El análisis arquitectónico de Claude Code muestra precisamente esta transición: el núcleo del sistema se organiza alrededor de un bucle que llama al modelo, ejecuta herramientas y repite, mientras que la mayor parte de la complejidad arquitectónica reside en los sistemas que rodean ese bucle, como permisos, gestión de contexto, extensibilidad, delegación en subagentes y persistencia de sesión .

Este cambio es importante porque altera la pregunta fundamental. Cuando un modelo solo produce texto, el problema central puede formularse en términos de calidad de la respuesta, alineamiento, factualidad o utilidad. Cuando el modelo se integra en un agente que actúa, la pregunta se desplaza hacia la arquitectura que gobierna esa acción. Ya no basta con preguntar si el sistema puede generar una respuesta adecuada en un turno concreto; hay que preguntar cómo mantiene continuidad, cómo decide qué hacer a continuación, cómo revisa sus compromisos, cómo representa lo que todavía no sabe, cómo detecta inconsistencias y bajo qué condiciones considera terminada una tarea.

En este contexto, la noción de agente introduce una exigencia adicional. Un agente no es simplemente un modelo más grande ni una interfaz conversacional más sofisticada. Es un sistema que percibe algún tipo de entrada, decide qué acción ejecutar y modifica, directa o indirectamente, un entorno. Esta capacidad de actuar amplifica el valor práctico de los modelos de lenguaje, pero también hace más visibles sus límites arquitectónicos. Cuanto más autónomo y operativo se vuelve el sistema, más relevante resulta comprender dónde reside el estado que guía su comportamiento.

## 1.2. La paradoja: acción competente sin deliberación explícita

Los agentes basados en modelos de lenguaje muestran ya una competencia operativa notable. Pueden descomponer tareas, invocar herramientas, interpretar observaciones, corregir errores y producir trayectorias de trabajo que, en muchos casos, resultan eficaces. Sin embargo, esta competencia no implica necesariamente que el sistema delibere en sentido fuerte. Un agente puede ejecutar una secuencia de pasos razonable sin disponer de una representación explícita, estructurada y verificable del proceso deliberativo que supuestamente está llevando a cabo.

Esta distinción es central para el presente trabajo. En el uso ordinario, suele decirse que un modelo “razona” cuando produce una explicación coherente o cuando encadena varios pasos hasta llegar a una conclusión. Pero, desde una perspectiva arquitectónica, esa caracterización resulta insuficiente. Deliberar no consiste únicamente en generar una cadena plausible de inferencias, ni en mantener una conversación larga, ni en llamar herramientas cuando el contexto lo sugiere. Deliberar implica operar sobre un estado interno en el que existan compromisos, alternativas, evidencias, conflictos, lagunas y criterios de cierre. Implica también que ese estado pueda revisarse, inspeccionarse y gobernarse de manera relativamente explícita.

En muchas arquitecturas actuales, el proceso de trabajo del agente queda distribuido entre la ventana de contexto del modelo, el historial conversacional, las salidas de herramientas, memorias auxiliares, resúmenes, logs de ejecución y mecanismos de reflexión textual. Todos estos elementos son útiles y, en muchos casos, indispensables. No obstante, no equivalen por sí mismos a un estado deliberativo explícito. El contexto permite continuidad local, pero no garantiza estructura epistémica. Los logs permiten reconstruir eventos, pero no necesariamente representan las razones, tensiones o compromisos del sistema como objetos manipulables. Las memorias vectoriales facilitan recuperación semántica, pero no expresan de forma nativa relaciones como “esta evidencia sostiene esta hipótesis”, “este conflicto bloquea el cierre” o “este supuesto ha sido desafiado”.

La diferencia puede formularse de manera sencilla: los agentes actuales pueden conservar historia, pero no siempre representan deliberación. Pueden registrar qué ocurrió, pero no necesariamente formalizan qué significa cada elemento dentro del proceso de razonamiento. Pueden producir una respuesta final, pero no siempre disponen de una condición interna verificable que determine que el estado de la deliberación es suficiente para comprometer esa respuesta.

Esta paradoja no debe interpretarse como una negación de las capacidades de los agentes basados en LLM. Al contrario, parte precisamente de reconocer su potencia. El problema que motiva esta tesis no es que los agentes LLM sean inútiles, frágiles o incapaces de planificar. El problema es más específico: en el sentido fuerte adoptado por este trabajo, la deliberación requiere que el razonamiento tenga forma de estado, y muchas arquitecturas agentivas contemporáneas siguen ubicando el centro de gravedad del razonamiento en el flujo textual de contexto y generación.

## 1.3. Máquinas como socios de pensamiento: legibilidad, confianza y estado

La importancia de esta cuestión se entiende mejor si se sitúa dentro de una aspiración más amplia: construir sistemas que no sean únicamente herramientas de productividad, sino colaboradores cognitivos. Collins et al. proponen precisamente este desplazamiento conceptual al distinguir entre máquinas como herramientas para pensar y máquinas como *thought partners*, es decir, sistemas capaces de pensar con las personas y no solo de ejecutar instrucciones aisladas. Según esta perspectiva, un buen socio de pensamiento debería satisfacer tres condiciones generales: entender al usuario, ser comprensible para el usuario y compartir con él una representación suficientemente adecuada del mundo, del dominio o de la tarea .

La segunda condición resulta especialmente relevante para este trabajo. Un sistema que colabora cognitivamente con una persona no debe limitarse a producir una respuesta correcta o útil; debe comportarse de manera legible. El usuario debería poder comprender, al menos en un nivel adecuado de abstracción, qué está considerando el sistema, por qué avanza en una determinada dirección, qué información le falta y qué justifica su conclusión. La colaboración cognitiva exige, por tanto, algo más que rendimiento. Exige una forma de auditabilidad.

La literatura sobre socios de pensamiento subraya también la necesidad de diseñar explícitamente estas propiedades, en lugar de esperar que emerjan de forma frágil como subproducto de sistemas entrenados para otros fines. En particular, se defiende la utilidad de modelos estructurados del humano, del mundo y de la tarea como base para construir sistemas colaborativos más robustos y comprensibles . Esta idea conecta directamente con la motivación de CogMate: si se desea que un agente sea comprensible en su proceso de razonamiento, no basta con observar su respuesta final; es necesario que el propio proceso deje una huella estructurada.

Desde esta perspectiva, la auditabilidad no es un añadido externo a la arquitectura. No consiste únicamente en guardar logs o en pedir al modelo una explicación posterior. Una explicación posterior puede ser útil, pero sigue siendo una reconstrucción textual. Lo que se necesita, si se aspira a una deliberación más controlable, es que el sistema represente durante la ejecución los objetos mismos de su razonamiento: las preguntas abiertas, las hipótesis candidatas, las evidencias disponibles, los conflictos detectados, los supuestos bajo los que opera y las condiciones que permitirían cerrar el proceso.

CogMate se sitúa en ese espacio. No pretende resolver el problema general de construir socios de pensamiento humanos en toda su amplitud. Su objetivo es más acotado: explorar cómo una arquitectura de agente basada en LLM puede hacer explícito el estado epistémico de su deliberación, de modo que el proceso no quede absorbido por el contexto textual del modelo, sino que se convierta en un objeto simbólico inspeccionable.

## 1.4. Deliberación en sentido fuerte: compromisos, revisión y cierre

El término deliberación puede utilizarse de muchas maneras. En este trabajo se adopta una definición exigente y arquitectónica. Deliberar no significa simplemente responder tras varios pasos, ni generar una cadena de pensamiento, ni producir una explicación razonada en lenguaje natural. Deliberar significa transformar de manera controlada un estado explícito de compromisos epistémicos.

Ese estado debe permitir representar, como mínimo, qué pregunta se está intentando responder, qué hipótesis se consideran candidatas, qué evidencias las sostienen o las contradicen, qué inferencias conectan evidencias e hipótesis, qué información falta, qué conflictos permanecen activos y qué supuestos sostienen la línea de razonamiento. Además, debe permitir revisar esos elementos a lo largo del tiempo. Una hipótesis inicialmente plausible puede quedar debilitada por nueva evidencia; un supuesto puede ser cuestionado; una laguna puede impedir el cierre; un conflicto puede obligar a reconsiderar una conclusión provisional.

La deliberación exige, por tanto, tres propiedades fundamentales.

En primer lugar, exige **estado explícito**. El proceso no puede residir únicamente en una secuencia textual de mensajes o en la activación interna del modelo. Debe existir una estructura externa al flujo generativo inmediato, capaz de representar entidades y relaciones del razonamiento en curso.

En segundo lugar, exige **revisión controlada**. Deliberar no es acumular información de forma monótona. Es posible que nueva evidencia obligue a retractar, matizar o reorganizar compromisos previos. Una arquitectura deliberativa debe poder representar esa dinámica sin perder coherencia estructural.

En tercer lugar, exige **criterios de cierre**. Un proceso deliberativo no termina simplemente porque se haya agotado un número máximo de pasos o porque el modelo haya decidido dejar de actuar. Idealmente, termina cuando el estado alcanza una configuración suficiente: cuando la pregunta está respondida de manera funcional, existe al menos una hipótesis adecuadamente soportada, no quedan conflictos críticos activos y no hay lagunas bloqueantes que impidan comprometer una respuesta.

Esta definición no pretende afirmar que toda forma de razonamiento humano funcione de manera simbólica, ni que los modelos de lenguaje carezcan por completo de capacidades deliberativas. Su función es delimitar el tipo de deliberación que esta tesis estudia: una deliberación arquitectónicamente representada, auditable y gobernada por reglas de actualización. En ese sentido, el trabajo adopta una posición clara: para que un agente basado en LLM delibere en este sentido fuerte, el razonamiento debe adquirir forma de estado.

## 1.5. Problema de investigación

La evolución reciente de los agentes LLM plantea así un problema arquitectónico específico. Por un lado, los modelos de lenguaje aportan una capacidad inédita para interpretar lenguaje natural, generar contenido semánticamente rico, adaptarse a dominios abiertos y operar sobre tareas poco estructuradas. Por otro lado, cuando estos modelos se integran en agentes, el proceso de razonamiento suele quedar organizado mediante contexto, memoria conversacional, llamadas a herramientas, trazas textuales y mecanismos de reflexión. Estos recursos permiten continuidad y acción, pero no garantizan por sí mismos la existencia de un estado deliberativo explícito.

El problema de investigación puede formularse del siguiente modo:

> ¿Cómo puede diseñarse un agente basado en LLM cuya deliberación no dependa únicamente del contexto textual del modelo, sino de un estado epistémico explícito, consultable, revisable y cerrable mediante condiciones verificables?

Esta pregunta implica varias subpreguntas. En primer lugar, qué tipo de representación debe adoptar ese estado. En segundo lugar, qué conceptos mínimos son necesarios para representar una deliberación. En tercer lugar, cómo debe interactuar el LLM con ese estado sin convertirse en su autoridad soberana. En cuarto lugar, qué mecanismo de control puede decidir qué transformación aplicar en cada paso. Finalmente, cómo puede observarse en ejecución que la arquitectura produce efectivamente separación de roles, auditabilidad, revisión y cierre.

El hueco que se aborda no está, por tanto, en la ausencia de agentes capaces de actuar. Tampoco está en la ausencia de teorías clásicas sobre deliberación, ni en la ausencia de métodos neuro-simbólicos. El hueco se encuentra en la intersección de estos tres elementos: falta una arquitectura que aplique la integración neuro-simbólica al propio estado epistémico de la deliberación en agentes LLM.

La literatura sobre conceptos neuro-simbólicos ofrece una inspiración relevante para esta formulación. Mao, Tenenbaum y Wu proponen agentes que adquieren un vocabulario de conceptos neuro-simbólicos, como objetos, relaciones y acciones, representados mediante una combinación de programas simbólicos y redes neuronales, y capaces de componerse para resolver tareas nuevas . CogMate toma esta intuición general —la combinación de grounding neuronal y estructura simbólica—, pero la desplaza a otro dominio: en lugar de conceptos perceptivos o de acción, propone conceptos epistémicos para representar el razonamiento en curso.

## 1.6. Hipótesis arquitectónica

La hipótesis central de este trabajo es que la deliberación de un agente basado en LLM puede hacerse más auditable, revisable y controlable si se externaliza en un grafo simbólico epistémico y si la evolución de ese grafo se gobierna mediante operadores deliberativos.

Esta hipótesis se concreta en la arquitectura CogMate. CogMate separa el proceso generativo del modelo de lenguaje del estado deliberativo sobre el que opera el sistema. El LLM no escribe libremente sobre la memoria ni decide de manera soberana cuándo ha terminado la deliberación. Su función principal es producir contenido epistémico provisional: posibles preguntas, hipótesis, evidencias, justificaciones, conflictos, lagunas o revisiones. Ese contenido, sin embargo, solo adquiere validez dentro del sistema cuando se incorpora a una estructura simbólica controlada.

El centro de la arquitectura es el **workbench**, un grafo RDF que representa el estado activo de la deliberación. Este grafo no se concibe como una memoria general ni como un repositorio acumulativo de información, sino como un espacio de trabajo epistémico. En él se representan las entidades que intervienen en el razonamiento y las relaciones que las conectan. De este modo, el proceso deliberativo deja de ser únicamente una secuencia de mensajes y pasa a ser una configuración mutable de objetos simbólicos.

Sobre ese workbench opera un conjunto acotado de operadores deliberativos. Cada operador representa una transformación legítima del estado: enmarcar el problema, adquirir evidencia, sintetizar información, reconsiderar compromisos o comprometer una respuesta final. La selección de operadores no depende únicamente de la iniciativa textual del modelo, sino del estado actual del grafo, de las precondiciones de cada operador y de una heurística que estima la distancia epistémica al cierre.

Finalmente, la arquitectura introduce una condición de suficiencia. Esta condición determina cuándo el estado deliberativo puede considerarse suficientemente resuelto como para autorizar una respuesta final. La terminación ideal del proceso no ocurre porque el sistema haya agotado un número de pasos, sino porque el workbench satisface una serie de propiedades verificables.

## 1.7. Objetivos del trabajo

El objetivo general de este trabajo es diseñar, implementar y analizar una arquitectura neuro-simbólica para agentes basados en LLM en la que la deliberación se represente como un estado epistémico explícito, gobernado por operadores y susceptible de inspección.

Este objetivo general se descompone en cuatro objetivos específicos.

El primer objetivo es **conceptual**. Se busca precisar qué significa deliberación explícita en el contexto de agentes basados en LLM. Para ello, el trabajo distingue entre competencia operativa, razonamiento textual y deliberación arquitectónicamente representada. Esta distinción permite formular con mayor precisión el hueco que CogMate pretende ocupar.

El segundo objetivo es **arquitectónico**. Se propone una arquitectura compuesta por tres pilares: un estado deliberativo estructurado en forma de workbench, una interfaz neural-simbólica asimétrica entre el LLM y el grafo, y un ciclo formal de control basado en operadores, heurística y condición de suficiencia.

El tercer objetivo es **implementativo**. Se desarrolla un prototipo funcional de CogMate que materializa el ciclo deliberativo mediante operadores como `Frame`, `Probe`, `Synthesize`, `Reconsider` y `CommitAnswer`. La implementación debe permitir observar cómo el sistema crea, modifica y consulta el estado deliberativo durante la ejecución.

El cuarto objetivo es **analítico**. Se estudia una ejecución concreta del sistema para comprobar si las propiedades defendidas en el diseño aparecen efectivamente en la práctica. En particular, se analizan trazas de operadores y fragmentos RDF para observar separación de roles, auditabilidad, corrección no monótona y terminación mediante suficiencia verificable.

## 1.8. Contribuciones

El trabajo realiza cinco contribuciones principales.

La primera contribución es una **conceptualización arquitectónica de la deliberación** en agentes LLM. Frente a interpretaciones que identifican razonamiento con producción de texto razonado, este trabajo defiende que la deliberación, en sentido fuerte, requiere la evolución controlada de un estado epistémico explícito.

La segunda contribución es la definición de un **vocabulario epistémico mínimo** para representar ese estado. Dicho vocabulario incluye preguntas, subpreguntas, hipótesis, evidencias, warrants, gaps, conflictos y supuestos. Estos conceptos no se introducen como etiquetas descriptivas, sino como unidades funcionales del proceso deliberativo.

La tercera contribución es una **arquitectura neuro-simbólica asimétrica**. El LLM aporta flexibilidad semántica, interpretación de entradas abiertas y generación de contenido epistémico provisional. El componente simbólico, por su parte, conserva la autoridad sobre el estado, valida las transformaciones y gobierna la evolución del ciclo.

La cuarta contribución es un **modelo de control deliberativo** basado en operadores. El sistema no modifica el estado de manera arbitraria, sino mediante un conjunto definido de transformaciones: enmarcar, explorar, sintetizar, reconsiderar y comprometer. Esta gramática operacional permite conectar la deliberación con condiciones de precondición, efectos, heurística y cierre.

La quinta contribución es una **realización ejecutable y trazable**. El prototipo permite observar el proceso deliberativo mediante logs de ejecución y grafos RDF. Esto hace posible analizar no solo la respuesta final, sino la estructura del razonamiento que condujo a ella.

## 1.9. Alcance y limitaciones

Este trabajo tiene un alcance deliberadamente acotado. No pretende resolver el problema general de la inteligencia artificial, ni demostrar que CogMate sea superior a todos los agentes LLM existentes en cualquier tarea. Tampoco pretende sustituir los mecanismos actuales de memoria, tool use, planificación o reflexión textual. Su objetivo es más específico: explorar una forma arquitectónica para representar y gobernar explícitamente la deliberación de un agente basado en LLM.

La implementación desarrollada debe entenderse como un prototipo de investigación. Su finalidad principal no es competir en rendimiento con sistemas de producción, sino materializar una hipótesis arquitectónica y permitir su análisis. Por ello, la evaluación se centra en propiedades estructurales del proceso —separación de roles, auditabilidad, revisión y cierre— más que en métricas generales de productividad o precisión.

Asimismo, la arquitectura no elimina la incertidumbre asociada al uso de LLMs. El modelo sigue generando contenido semántico provisional y puede producir propuestas incompletas, erróneas o mal fundamentadas. La aportación de CogMate no consiste en hacer infalible al componente neuronal, sino en impedir que su salida agote por sí sola la autoridad del sistema. La estructura simbólica no garantiza verdad, pero sí permite representar, inspeccionar y condicionar el proceso mediante el cual una respuesta llega a ser comprometida.

Finalmente, el uso de RDF/OWL como sustrato representacional no debe interpretarse como la única solución posible. La tesis no defiende que todo agente deliberativo deba implementarse necesariamente mediante grafos semánticos. Defiende que, para los objetivos de esta arquitectura, un grafo simbólico consultable ofrece una forma adecuada de representar entidades epistémicas, relaciones inferenciales, estados y condiciones de integridad.

## 1.10. Estructura del documento

El resto del documento se organiza del siguiente modo.

El **Capítulo 2** presenta el estado del arte y el posicionamiento arquitectónico de CogMate. La revisión se organiza como una progresión argumental: primero se analiza el giro agentivo de los LLM; después se discuten los límites del estado implícito basado en contexto, memoria y trazas; a continuación se recupera la tradición de deliberación como operación sobre estado explícito; posteriormente se introduce la inteligencia neuro-simbólica como espacio de integración; finalmente se justifica el desplazamiento desde conceptos perceptivos hacia conceptos epistémicos y se sitúa CogMate en ese hueco.

El **Capítulo 3** desarrolla la arquitectura propuesta. El diseño se articula en torno a tres pilares: el workbench como estado deliberativo estructurado, la interfaz bidireccional neural-simbólica y el ciclo formal de control. En este capítulo se definen el vocabulario epistémico, los operadores deliberativos, la heurística de orientación y la condición de suficiencia.

El **Capítulo 4** presenta la realización del ciclo deliberativo en una ejecución concreta. A partir de trazas y fragmentos RDF, se analiza cómo las propiedades defendidas en el diseño aparecen en la práctica: la separación de roles entre motor simbólico y LLM, la auditabilidad del estado, la corrección no monótona mediante reconsideración y la terminación por suficiencia verificable.

Los capítulos posteriores abordan la evaluación, discusión, limitaciones y líneas futuras del trabajo. En conjunto, la tesis no propone simplemente un agente que usa herramientas o conserva memoria, sino una arquitectura en la que el razonamiento deliberativo adquiere forma explícita, inspeccionable y gobernable.
