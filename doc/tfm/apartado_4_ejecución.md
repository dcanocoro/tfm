## 4. Realización del ciclo deliberativo: del diseño abstracto a una ejecución verificable

El capítulo 3 formuló CogMate como una arquitectura deliberativa apoyada en cuatro propiedades globales: separación de roles entre control simbólico y generación neuronal, auditabilidad del estado de razonamiento, corrección no monótona y terminación por suficiencia verificable. El propósito de esta sección es más acotado que el del capítulo anterior. No se trata de volver a definir esos componentes, sino de comprobar que sus efectos son observables en la ejecución real del sistema.

La evidencia utilizada procede de una sesión en la que el usuario formula la pregunta: *"¿Qué es mejor en este contexto, una hipoteca a tipo fijo o a tipo variable?"*. La cuestión no es si la respuesta final resulta razonable en términos coloquiales, sino si la trayectoria de ejecución exhibe las propiedades arquitectónicas defendidas en el diseño. Por ello, el análisis se apoya simultáneamente en la traza de operadores y en el estado RDF persistido tras la ejecución.

La secuencia observada es la siguiente:

```text id="traza1"
step 0 -> Frame
step 1 -> Probe
step 2 -> Synthesize
step 3 -> Reconsider
step 4 -> Probe
step 5 -> Synthesize
step 6 -> Reconsider
step 7 -> CommitAnswer
```

Esta traza basta para descartar dos lecturas simplificadoras. La primera sería leer el sistema como una cadena fija de recuperación y respuesta. La segunda sería leerlo como una simple conversación con herramientas gobernada enteramente por el LLM. La repetición de `Probe`, `Synthesize` y `Reconsider`, junto con el hecho de que `CommitAnswer` aparece sólo al final, indica que la secuencia depende del estado del *workbench* y no de un guion procedural lineal.

### 4.1. Condiciones previas e inicialización del estado

Antes del primer operador visible, `SymbolicEngine.astream_loop` inicializa una `BeliefBase`, crea un `WorkbenchAPI`, limpia el contenido deliberativo previo y asegura la existencia de un `DeliberativeContext`. Esta preparación no constituye todavía deliberación, pero sí fija una condición de posibilidad del ciclo: el sistema no opera sobre contexto textual implícito, sino sobre una estructura explícita compuesta por TBox, `world_graph` y `workbench_graph`.

Esa separación materializa en ejecución la distinción formulada en el capítulo 3 entre memoria consolidada y razonamiento en curso. `World` contiene aquello que queda comprometido más allá del episodio deliberativo actual; `Workbench` contiene preguntas, hipótesis, evidencias, conflictos, *gaps* y pasos de ejecución pertenecientes a la deliberación activa. La separación es visible tanto en la persistencia como en la API: las lecturas pueden operar sobre la unión de grafos, pero las escrituras deben especificar si afectan a `world` o a `workbench`.

El mensaje del usuario también se incorpora al grafo antes de que se ejecute ningún operador. `set_latest_user_message` lo registra como instancia de `UserMessage` y lo enlaza con `DeliberativeContext`. Desde ese momento, la entrada deja de ser únicamente una cadena conversacional y pasa a ser una entidad consultable por SPARQL. En consecuencia, el primer paso del ciclo no consiste en "preguntar algo al modelo", sino en transformar una entrada textual en un problema deliberativo interno.

Esto se refleja en la primera decisión de planificación:

```text id="traza2"
Symbolic Plan: action - Selected: Frame - Candidates: ['Frame']
... Failing: root_question_present
```

La condición fallida es `root_question_present`. No se trata de una apreciación global sobre el estado, sino de una comprobación explícita del *workbench*: todavía no existe una `EpistemicQuestion` raíz y, por tanto, `Frame` es el único operador admisible. El comienzo del ciclo ya muestra, por tanto, dos rasgos del diseño: la deliberación depende de un estado formal previo y la selección de operadores está restringida por condiciones estructurales verificables.

### 4.2. Separación de roles e interfaz neural-simbólica en la traza

Una vez inicializado el contexto, la propiedad que aparece con más nitidez es la separación de roles. La capa simbólica decide qué operador puede ejecutarse, sobre qué objetivo y con qué argumentos; la capa neuronal produce una propuesta semántica compatible con el contrato del operador; y la mutación final del estado vuelve a quedar del lado simbólico.

La primera transición de este tipo se observa en `Frame`. La traza no registra una respuesta final, sino una reestructuración de la pregunta en subpreguntas e hipótesis:

```text id="traza3"
Operator 'Frame' ... semantics=Frame:
"¿Qué es mejor en este contexto, una hipoteca a tipo fijo o a tipo variable?"
con 3 subpreguntas e hipótesis ...
```

El resultado persistido muestra que la entrada textual ha quedado traducida a conceptos tipados del vocabulario epistémico:

```ttl id="ttl1"
ex:EpistemicQuestion_research_4_q_root_c0a57ed9 a ns1:EpistemicQuestion ;
    ns1:content "¿Qué es mejor en este contexto, una hipoteca a tipo fijo o a tipo variable?" ;
    ns1:questionType "Comparative" ;
    ns1:addressedBy ex:EpistemicHypothesis_research_4_h1_b2061940, ... .
```

```ttl id="ttl2"
ex:EpistemicSubQuestion_research_4_sq1_a5eff3c0 a ns1:EpistemicQuestion, ns1:EpistemicSubQuestion ;
    ex:priority 5.0 ;
    ns1:status "Answered" ;
    ns1:coverageDelta 0.9 ;
    ns1:content "¿Cuáles son las ventajas de una hipoteca a tipo fijo en comparación con una a tipo variable?" .
```

Lo que verifica este fragmento no es simplemente que el sistema "guarda" una pregunta, sino que el resultado del operador queda expresado en el mismo lenguaje formal que después utilizarán el planificador, la heurística y el evaluador de suficiencia. La salida neuronal no actúa como texto soberano; actúa como propuesta de creación y transición de conceptos que la capa simbólica valida e incorpora al *workbench* mediante `create`, `link` y `transition`.

La misma asimetría aparece en `Probe`. El operador no se lanza sobre un objetivo elegido libremente por el LLM. Su especificación filtra en el *workbench* las subpreguntas o hipótesis con cobertura insuficiente y selecciona una según tipo, prioridad y cobertura acumulada. La traza resume ese resultado:

```text id="traza4"
Operator 'Probe' executed via 'probe_target' ...
semantics=Probe: gathered 3 evidence items for
"¿Cuáles son las ventajas de una hipoteca a tipo fijo en comparación con una a tipo variable?"
```

La evidencia que entra en el grafo ya no es un resultado de búsqueda sin tipado, sino una instancia de `EpistemicEvidence` enlazada explícitamente a hipótesis:

```ttl id="ttl3"
ex:EpistemicEvidence_research_4_e1_d7f16f5f a ns1:EpistemicEvidence ;
    ns1:modality "Document" ;
    ns1:status "Assessed" ;
    ns1:strength 0.9 ;
    ns1:supportsHypothesis ex:EpistemicHypothesis_research_4_h1_b2061940,
                           ex:EpistemicHypothesis_research_4_h3_21e0775f ;
    ns1:contradictsHypothesis ex:EpistemicHypothesis_research_4_h2_bab41cd6 .
```

La separación de roles se aprecia aquí en un punto adicional. El LLM puede contribuir a evaluar relevancia, polaridad o fuerza de una evidencia, pero no decide por sí mismo ni la selección del objetivo ni la forma final de la mutación sobre el estado. Esa mutación sólo se materializa cuando `SemanticExecutor` valida la salida contra `OperatorOutput` y la traduce a efectos epistémicos tipados. La interfaz neural-simbólica queda así observada en ejecución como una asimetría operativa y no sólo como un principio de diseño.

### 4.3. Auditabilidad: la deliberación como grafo inspeccionable

La segunda propiedad formulada en el capítulo 3 es la auditabilidad. En esta ejecución, esa propiedad puede observarse en dos niveles: en la estructura del estado epistémico y en el historial de transformaciones aplicado sobre él.

La traza de `Synthesize` permite ver el primer nivel:

```text id="traza5"
Operator 'Synthesize' ...
Una hipoteca a tipo fijo es más adecuada... Open->Supported(0.80)
Una hipoteca a tipo variable puede ser más beneficiosa... Open->Uncertain(0.40)
| +3 warrant | +1 gap | +1 conflict
```

Lo que aquí aparece en lenguaje resumido queda fijado en el grafo mediante entidades diferenciadas:

```ttl id="ttl4"
ex:EpistemicWarrant_research_4_w1_2851edb7 a ns1:EpistemicWarrant ;
    ns1:connectsEvidence ex:EpistemicEvidence_research_4_e1_d7f16f5f, ... ;
    ns1:connectsHypothesis ex:EpistemicHypothesis_research_4_h1_b2061940 ;
    ns1:strength 0.9 ;
    ns1:defeasible true .
```

```ttl id="ttl5"
ex:EpistemicGap_research_4_g1_1b54bc62 a ns1:EpistemicGap ;
    ns1:blocksHypothesis ex:EpistemicHypothesis_research_4_h2_bab41cd6 ;
    ns1:criticality "Blocking" ;
    ns1:status "Open" .
```

```ttl id="ttl6"
ex:EpistemicConflict_research_4_c1_ae17a52c a ns1:EpistemicConflict ;
    ns1:conflictBetween ex:EpistemicHypothesis_research_4_h1_b2061940,
                        ex:EpistemicHypothesis_research_4_h2_bab41cd6 ;
    ns1:severity "Critical" ;
    ns1:status "Resolved" .
```

La diferencia frente a una arquitectura puramente contextual no consiste sólo en que "haya más estructura". Consiste en que el sistema deja rastros distintos para objetos epistémicamente distintos. La insuficiencia informativa queda representada como `EpistemicGap`; la tensión entre líneas incompatibles, como `EpistemicConflict`; y la conexión inferencial entre evidencia e hipótesis, como `EpistemicWarrant`. El resultado es un estado en el que puede reconstruirse qué sostiene una hipótesis, qué la bloquea y qué la enfrenta a alternativas incompatibles.

El *warrant* merece una observación adicional porque conecta esta sección con el marco teórico de los capítulos 2 y 3. El atributo `defeasible true` no es un detalle accesorio del nodo, sino la condición que permite que la inferencia permanezca abierta a derrota posterior. La evidencia no apoya mecánicamente una hipótesis; la apoya a través de una conexión inferencial que el sistema puede después desafiar, debilitar o retirar. La derrotabilidad que en el capítulo 2 aparecía como exigencia teórica queda aquí materializada como propiedad del grafo.

El segundo nivel de auditabilidad aparece en el historial de ejecución. El contexto deliberativo conserva una secuencia ordenada de pasos:

```ttl id="ttl7"
ex:DeliberativeContext_research_4 a ns1:DeliberativeContext ;
    ex:hasExecutionStep ex:ExecStep_research_4_91a8aafa, ...,
                        ex:ExecStep_research_4_fc11e2fe .
```

```ttl id="ttl8"
ex:ExecStep_research_4_91a8aafa a ex:ExecutionStep ;
    ex:operatorId "Frame" ;
    ex:stepIndex 0 .

ex:ExecStep_research_4_fc11e2fe a ex:ExecutionStep ;
    ex:operatorId "CommitAnswer" ;
    ex:stepIndex 7 .
```

Esto permite reconstruir retrospectivamente no sólo el estado final, sino la secuencia de operadores que condujo a él. La auditabilidad ya no depende de *logs* de aplicación o de interpretar *prompts* y respuestas externas al sistema. La propia ontología de ejecución deja constancia de qué operador actuó, en qué orden y sobre qué contexto deliberativo.

### 4.4. Planificación, corrección no monótona y terminación formal

La tercera y la cuarta propiedades del diseño aparecen más claramente cuando se observa la segunda mitad de la traza. Después de la primera síntesis, el sistema todavía no puede cerrar. La razón no es que "falte pensar más" en un sentido informal, sino que persisten condiciones estructurales incompatibles con la suficiencia: al menos un conflicto activo y al menos un *gap* bloqueante.

La traza de planificación lo explicita:

```text id="traza6"
Symbolic Plan: action - Selected: Reconsider ...
heuristic_terms=... gaps_blocking_open=1, conflicts_active=1 ...
Failing: response_ready
```

La selección de `Reconsider` verifica dos aspectos del diseño. El primero es la orientación heurística de la trayectoria. `HeuristicFunction` no evalúa calidad discursiva ni similitud con una respuesta esperada; evalúa el estado del *workbench* en términos de preguntas abiertas, *gaps* bloqueantes, conflictos, *warrants* cuestionados, violaciones de invariantes e hipótesis soportadas. La ejecución observada confirma que esos términos no quedan confinados al nivel declarativo del diseño, sino que intervienen en la elección efectiva de operadores.

El segundo aspecto es la corrección no monótona. `Reconsider` no añade meramente más información; revisa compromisos ya adquiridos por el sistema cuando éstos han quedado debilitados por el estado global del grafo. La propia traza resume esa operación:

```text id="traza7"
Operator 'Reconsider' ...
Una hipoteca a tipo variable puede ser más beneficiosa... Uncertain->Retracted
| conflict Active->Resolved
```

La retractación se confirma en el estado final:

```ttl id="ttl9"
ex:EpistemicHypothesis_research_4_h2_bab41cd6 a ns1:EpistemicHypothesis ;
    ns1:content "Una hipoteca a tipo variable puede ser más beneficiosa si las tasas de interés están en descenso." ;
    ns1:status "Refuted" ;
    ns1:confidence 0.2 ;
    ns1:contradictedBy ex:EpistemicEvidence_research_4_e1_d7f16f5f, ... .
```

Frente a ella, otras dos hipótesis quedan en estado `Supported`:

```ttl id="ttl10"
ex:EpistemicHypothesis_research_4_h1_b2061940 a ns1:EpistemicHypothesis ;
    ns1:status "Supported" ;
    ns1:confidence 0.8 .

ex:EpistemicHypothesis_research_4_h3_21e0775f a ns1:EpistemicHypothesis ;
    ns1:status "Supported" ;
    ns1:confidence 0.8 .
```

La clausura del episodio no consiste, por tanto, en conservar intactas las hipótesis generadas al principio y añadirles más evidencia, sino en permitir que algunas de ellas sean derrotadas o retiradas a la luz de la deliberación. La no monotonicidad defendida en el capítulo 3 queda verificada aquí por una transición efectiva de estados y no sólo por la mera presencia del operador `Reconsider` en el repertorio.

El cierre del ciclo muestra la última propiedad: la terminación formal. Antes del paso final todavía aparece una condición fallida:

```text id="traza8"
step 7 ... Failing: critical_conflicts_resolved
```

Sólo cuando deja de fallar esa condición, el planificador ofrece `CommitAnswer` como finalizador:

```text id="traza9"
Symbolic Plan: action - Selected: CommitAnswer - Candidates: ['CommitAnswer']
... Failing: None
```

La terminación no depende aquí de haber alcanzado un número máximo de iteraciones ni de una decisión discrecional del modelo. Depende de `SufficiencyEvaluator`, que calcula una condición booleana sobre el *workbench*: pregunta raíz presente, respuesta disponible, ausencia de conflictos críticos activos, ausencia de *warrants* todavía desafiados y ausencia de violaciones de invariantes. La traza observada coincide con esa definición: `CommitAnswer` sólo aparece cuando la condición deja de fallar.

El propio destino de la respuesta final refuerza esa lectura. `CommitAnswer` no escribe en `workbench`, sino en `world`, mediante `AgentResponse` enlazado a la sesión. Con ello, el sistema separa el espacio de razonamiento revisable del espacio de resultado comprometido. La terminación formal no es sólo parada del ciclo; es transición desde deliberación activa a memoria consolidada.

### 4.5. Alcance de la evidencia presentada

La ejecución analizada permite afirmar que las propiedades arquitectónicas formuladas en el capítulo 3 son observables en el funcionamiento del sistema. La separación de roles aparece en la asimetría entre selección simbólica de operadores y propuesta neuronal de efectos tipados. La auditabilidad aparece en la posibilidad de inspeccionar tanto el estado epistémico como la secuencia de pasos que lo transformó. La corrección no monótona aparece en la retractación de hipótesis previamente abiertas o inciertas. La terminación formal aparece en la dependencia de `CommitAnswer` respecto de una condición de suficiencia calculada sobre el grafo.

Esta evidencia no prueba todavía superioridad empírica frente a otras arquitecturas, ni resuelve por sí sola cuestiones de robustez, coste o generalización. Tampoco demuestra que la heurística adoptada sea óptima ni que una única traza sea representativa de todos los casos. Lo que sí establece es un punto previo y necesario para el resto de la tesis: el diseño no queda en el nivel de formulación conceptual, sino que se deja observar en ejecución como una arquitectura efectivamente realizada.

Desde esa perspectiva, el apartado 4 cumple una función distinta de la de los capítulos 2 y 3. Allí se definieron el vocabulario, el modelo de control y las propiedades que la arquitectura debía satisfacer. Aquí se verifica que esos compromisos dejan huella en una sesión concreta. El capítulo siguiente podrá abordar ya la cuestión comparativa y experimental. Lo que esta sección aporta es la constatación de que el objeto que se va a evaluar no es una intuición de diseño, sino un sistema cuya deliberación produce un estado explícito, trazable, revisable y cerrable mediante condiciones verificables.
