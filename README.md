## 4.3. Realización del ciclo deliberativo: del diseño abstracto a una ejecución verificable

Hasta este punto, el capítulo ha mostrado que CogMate no delega el razonamiento en el contexto implícito del modelo, sino que lo redistribuye entre una memoria simbólica explícita, un protocolo de interfaz neural-simbólica y un planificador que actúa sobre ese estado. Sin embargo, una arquitectura de este tipo solo resulta convincente si puede observarse en funcionamiento. Por ello, esta sección no describe el código como si fuera documentación interna, sino que muestra, a partir de una ejecución real del sistema y del estado ontológico resultante, cómo los compromisos arquitectónicos del capítulo anterior se manifiestan empíricamente en el comportamiento del agente.

El interés de este análisis no reside en probar todavía que CogMate sea superior a otras arquitecturas en términos experimentales —esa es la tarea del capítulo siguiente—, sino en demostrar algo más básico y necesario: que las propiedades arquitectónicas defendidas conceptualmente son efectivamente realizables en una ejecución concreta. En otras palabras, la pregunta aquí no es si el sistema “responde bien”, sino si delibera de la forma que el diseño afirma.

### 4.3.1. Una ejecución real como evidencia arquitectónica

La traza analizada corresponde a una sesión en la que el usuario formula la pregunta: *“Qué es mejor en este contexto, una hipoteca a tipo fijo o a tipo variable?”*. La secuencia resultante no adopta la forma de una respuesta directa generada de una vez, sino la de un proceso deliberativo estructurado que atraviesa varias fases diferenciadas: estructuración inicial del problema, adquisición de evidencia, síntesis, reconsideración ante conflicto y cierre final.

Lo relevante es que esta secuencia no aparece como un guion rígido prefijado, sino como una trayectoria inducida por el estado del workbench. La traza muestra ocho pasos efectivos:

```text id="traza1"
step 0 → Frame
step 1 → Probe
step 2 → Synthesize
step 3 → Reconsider
step 4 → Probe
step 5 → Synthesize
step 6 → Reconsider
step 7 → CommitAnswer
```

Esta secuencia ya permite observar una propiedad central de la arquitectura: el sistema no sigue un pipeline lineal de recuperación y respuesta, sino un ciclo de control que puede volver sobre su propio estado. La aparición repetida de `Probe`, `Synthesize` y `Reconsider` muestra precisamente esa capacidad de revisión estructurada. No se trata de que el modelo “piense más” en un sentido informal, sino de que el sistema reabre el proceso cuando el estado epistémico todavía no satisface las condiciones de suficiencia.

La propia traza de planificación hace visible esta lógica. En el primer paso, el sistema selecciona `Frame` porque todavía no existe pregunta raíz en el workbench:

```text id="traza2"
Symbolic Plan: action - Selected: Frame - Candidates: ['Frame']
... Failing: root_question_present
```

La razón de selección no es una preferencia semántica del modelo, sino una condición estructural: mientras no haya pregunta raíz, el único operador admisible es el que construye esa estructura inicial. Tras su ejecución, la traza indica que la herramienta neuronal no devuelve una respuesta final, sino una estructuración del problema en subpreguntas e hipótesis:

```text id="traza3"
Operator 'Frame' ... semantics=Frame:
"¿Qué es mejor en este contexto, una hipoteca a tipo fijo o a tipo variable?"
con 3 subpreguntas e hipótesis ...
```

Aquí se ve con claridad la tesis central del sistema: el primer efecto del LLM no es contestar, sino reorganizar la pregunta en un espacio epistémico explícito. La salida neuronal adquiere valor no por su forma textual, sino porque se transforma en entidades tipadas del workbench.

### 4.3.2. Del texto a la estructura: huella ontológica de la deliberación

El resultado de `Frame` puede observarse directamente en la ontología persistida tras la ejecución. La pregunta original queda representada como una instancia de `EpistemicQuestion`, vinculada a tres hipótesis y a tres subpreguntas:

```ttl id="ttl1"
ex:EpistemicQuestion_research_4_q_root_c0a57ed9 a ns1:EpistemicQuestion ;
    ns1:addressedBy ex:EpistemicHypothesis_research_4_h1_b2061940,
                    ex:EpistemicHypothesis_research_4_h2_bab41cd6,
                    ex:EpistemicHypothesis_research_4_h3_21e0775f ;
    ns1:content "¿Qué es mejor en este contexto, una hipoteca a tipo fijo o a tipo variable?" ;
    ns1:questionType "Comparative" .
```

Las subpreguntas derivadas aparecen como objetos autónomos del workbench, con prioridad, cobertura y estado propio:

```ttl id="ttl2"
ex:EpistemicSubQuestion_research_4_sq1_a5eff3c0 a ns1:EpistemicQuestion,
        ns1:EpistemicSubQuestion ;
    ex:priority 5.0 ;
    ns1:content "¿Cuáles son las ventajas de una hipoteca a tipo fijo en comparación con una a tipo variable?" ;
    ns1:status "Answered" ;
    ns1:coverageDelta 0.9 .
```

```ttl id="ttl3"
ex:EpistemicSubQuestion_research_4_sq3_57b371db a ns1:EpistemicQuestion,
        ns1:EpistemicSubQuestion ;
    ex:priority 3.0 ;
    ns1:content "¿Cómo se comportan las tasas de interés en el tiempo para ambos tipos de hipotecas?" ;
    ns1:status "Open" ;
    ns1:coverageDelta 0.0 .
```

Estas instancias muestran por qué la estructura ontológica no es un adorno formal. La pregunta del usuario no permanece como una cadena de texto interpretada una sola vez por el modelo, sino que queda descompuesta en unidades con estado, prioridad y grado de cobertura. Esa descomposición hace posible que el planificador no decida sobre texto libre, sino sobre una representación explícita del progreso deliberativo.

### 4.3.3. Evidencia, warrants, gaps y conflictos: la deliberación como transformación del grafo

Tras el encuadre inicial, el sistema selecciona `Probe`, lo que corresponde a la fase de adquisición de evidencia. La traza muestra que, en el segundo paso, el operador recopila tres piezas de evidencia para la subpregunta de mayor prioridad:

```text id="traza4"
Operator 'Probe' executed via 'probe_target' ...
semantics=Probe: gathered 3 evidence items for
"¿Cuáles son las ventajas de una hipoteca a tipo fijo en comparación con una a tipo variable?"
```

En el workbench, esas adquisiciones aparecen como instancias de `EpistemicEvidence`, ya evaluadas y enlazadas a hipótesis específicas:

```ttl id="ttl4"
ex:EpistemicEvidence_research_4_e1_d7f16f5f a ns1:EpistemicEvidence ;
    ns1:description "Interés fijo o variable - Guía completa para elegir tu hipoteca | NN" ;
    ns1:modality "Document" ;
    ns1:status "Assessed" ;
    ns1:strength 0.9 ;
    ns1:supportsHypothesis ex:EpistemicHypothesis_research_4_h1_b2061940,
                           ex:EpistemicHypothesis_research_4_h3_21e0775f ;
    ns1:contradictsHypothesis ex:EpistemicHypothesis_research_4_h2_bab41cd6 .
```

Este fragmento es especialmente revelador porque muestra que la evidencia no se almacena como un simple documento recuperado, sino como una unidad epistémica con modalidad, fuerza, relevancia y relaciones explícitas de apoyo o contradicción. Es precisamente esta estructura la que permite que la siguiente fase, `Synthesize`, no sea un resumen textual arbitrario, sino una transformación del estado en términos de soporte, refutación, generación de warrants y detección de gaps.

La traza del tercer paso lo muestra con claridad:

```text id="traza5"
Operator 'Synthesize' ...
Una hipoteca a tipo fijo es más adecuada... Open→Supported(0.80)
Una hipoteca a tipo variable puede ser más beneficiosa... Open→Uncertain(0.40)
| +3 warrant | +1 gap | +1 conflict
```

La salida no consiste en “una conclusión”, sino en una reconfiguración del grafo deliberativo. Esa reconfiguración queda reflejada en la ontología con varias clases distintas. Primero, los warrants:

```ttl id="ttl5"
ex:EpistemicWarrant_research_4_w1_2851edb7 a ns1:EpistemicWarrant ;
    ns1:connectsEvidence ex:EpistemicEvidence_research_4_e1_d7f16f5f,
                         ex:EpistemicEvidence_research_4_e2_b12ebffc,
                         ex:EpistemicEvidence_research_4_e3_1da1ff78 ;
    ns1:connectsHypothesis ex:EpistemicHypothesis_research_4_h1_b2061940 ;
    ns1:strength 0.9 ;
    ns1:defeasible true .
```

Después, el gap abierto que bloquea una de las hipótesis:

```ttl id="ttl6"
ex:EpistemicGap_research_4_g1_1b54bc62 a ns1:EpistemicGap ;
    ns1:blocksHypothesis ex:EpistemicHypothesis_research_4_h2_bab41cd6 ;
    ns1:criticality "Blocking" ;
    ns1:description "There is a lack of specific data on future interest rate trends..." ;
    ns1:status "Open" .
```

Y finalmente, el conflicto crítico entre hipótesis incompatibles:

```ttl id="ttl7"
ex:EpistemicConflict_research_4_c1_ae17a52c a ns1:EpistemicConflict ;
    ns1:conflictBetween ex:EpistemicHypothesis_research_4_h1_b2061940,
                        ex:EpistemicHypothesis_research_4_h2_bab41cd6 ;
    ns1:severity "Critical" ;
    ns1:status "Resolved" .
```

La importancia de estos fragmentos no está solo en que “hay más datos” en el grafo, sino en que la arquitectura distingue formalmente entre tipos de insuficiencia epistémica. La falta de evidencia futura no aparece mezclada con la evidencia ya adquirida, ni la incompatibilidad entre hipótesis aparece subsumida en una mera caída de confianza. El sistema separa evidencia, warrant, gap y conflicto porque necesita operar de forma distinta sobre cada uno de ellos.

### 4.3.4. Reconsideración y corrección no monótona

Una de las propiedades más importantes defendidas en el capítulo conceptual era la capacidad de corrección no monótona. La traza ofrece aquí una evidencia especialmente valiosa. Después de la primera síntesis, el estado no es todavía suficiente: existe un conflicto activo y permanece al menos un gap bloqueante. Por ello, el planificador selecciona `Reconsider`:

```text id="traza6"
Symbolic Plan: action - Selected: Reconsider ...
heuristic_terms=... gaps_blocking_open=1, conflicts_active=1 ...
Failing: response_ready
```

La reconsideración no es una “segunda oportunidad” retórica, sino una operación formal sobre el grafo. El sistema identifica que una hipótesis previamente abierta o incierta debe retraerse o refutarse a la luz de la evidencia acumulada y del conflicto activo. La propia traza lo expresa:

```text id="traza7"
Operator 'Reconsider' ...
Una hipoteca a tipo variable puede ser más beneficiosa... Uncertain→Retracted
| conflict Active→Resolved
```

Más adelante, tras nueva evidencia y una nueva síntesis, el mismo operador vuelve a aplicarse:

```text id="traza8"
Operator 'Reconsider' ...
Refuted→Refuted ...
| conflict Active→Resolved
```

Este punto merece subrayarse: el sistema no termina cuando encuentra una hipótesis apoyada, sino cuando ha resuelto suficientemente las tensiones internas del estado. La deliberación, por tanto, no es aditiva en sentido simple; incorpora mecanismos de revisión y retractación. Esa propiedad es precisamente la que distingue un espacio deliberativo explícito de una simple agregación progresiva de texto generado.

La ontología final confirma este comportamiento. La hipótesis favorable a la hipoteca variable ya no permanece abierta ni meramente incierta, sino explícitamente refutada:

```ttl id="ttl8"
ex:EpistemicHypothesis_research_4_h2_bab41cd6 a ns1:EpistemicHypothesis ;
    ns1:content "Una hipoteca a tipo variable puede ser más beneficiosa si las tasas de interés están en descenso." ;
    ns1:status "Refuted" ;
    ns1:confidence 0.2 ;
    ns1:contradictedBy ex:EpistemicEvidence_research_4_e1_d7f16f5f,
                       ex:EpistemicEvidence_research_4_e2_b12ebffc,
                       ex:EpistemicEvidence_research_4_e3_1da1ff78 .
```

Frente a ella, dos hipótesis quedan soportadas: una orientada a la conveniencia del tipo fijo en determinados contextos macroeconómicos, y otra más general, que reconoce la dependencia respecto de la situación financiera y tolerancia al riesgo del prestatario:

```ttl id="ttl9"
ex:EpistemicHypothesis_research_4_h1_b2061940 a ns1:EpistemicHypothesis ;
    ns1:content "Una hipoteca a tipo fijo es más adecuada en un entorno de tasas de interés crecientes." ;
    ns1:status "Supported" ;
    ns1:confidence 0.8 .
```

```ttl id="ttl10"
ex:EpistemicHypothesis_research_4_h3_21e0775f a ns1:EpistemicHypothesis ;
    ns1:content "La elección entre hipoteca a tipo fijo y variable depende de la situación financiera y tolerancia al riesgo del prestatario." ;
    ns1:status "Supported" ;
    ns1:confidence 0.8 .
```

El resultado no es una reducción trivial del problema a una sola respuesta monolítica, sino una clausura argumentativa donde coexisten una preferencia práctica y una condición contextual más general. Precisamente por eso el agente puede cerrar con una respuesta final matizada sin borrar la estructura deliberativa que la sostiene.

### 4.3.5. Terminación por suficiencia, no por agotamiento

La última propiedad que la ejecución permite observar de forma especialmente clara es la naturaleza del cierre. El sistema no termina en cuanto aparece una hipótesis apoyada, ni cuando se alcanza un número arbitrario de iteraciones. Antes del último paso, la traza de planificación indica todavía una condición fallida:

```text id="traza9"
step 7 ... Failing: critical_conflicts_resolved
```

Solo en el octavo paso, una vez resuelto el conflicto crítico y satisfechas las condiciones estructurales del evaluador de suficiencia, el único candidato disponible pasa a ser `CommitAnswer`:

```text id="traza10"
Symbolic Plan: action - Selected: CommitAnswer - Candidates: ['CommitAnswer']
... Failing: None
```

Este detalle es arquitectónicamente decisivo. El cierre no está disparado por una convención procedural del tipo “después de sintetizar, responde”, sino por una condición verificable del estado. La respuesta final se genera únicamente cuando el grafo deliberativo alcanza un grado de suficiencia aceptable.

La propia traza de ejecución resume el contenido final comprometido:

```text id="traza11"
CommitAnswer:
En el contexto actual, una hipoteca a tipo fijo es generalmente la mejor opción...
```

Pero lo importante es que esta respuesta ya no aparece como un acto generativo aislado. Llega después de un historial explícito de ejecución, visible en el `DeliberativeContext`:

```ttl id="ttl11"
ex:DeliberativeContext_research_4 a ns1:DeliberativeContext ;
    ex:hasExecutionStep ex:ExecStep_research_4_91a8aafa,
                        ex:ExecStep_research_4_d35b19e3,
                        ex:ExecStep_research_4_7eb21dc4,
                        ex:ExecStep_research_4_817ecd83,
                        ex:ExecStep_research_4_e20e9ad5,
                        ex:ExecStep_research_4_a0d6ab2b,
                        ex:ExecStep_research_4_0fcfd99c,
                        ex:ExecStep_research_4_fc11e2fe .
```

Y cada uno de esos pasos queda tipado y ordenado:

```ttl id="ttl12"
ex:ExecStep_research_4_91a8aafa a ex:ExecutionStep ;
    ex:operatorId "Frame" ;
    ex:stepIndex 0 .

ex:ExecStep_research_4_fc11e2fe a ex:ExecutionStep ;
    ex:operatorId "CommitAnswer" ;
    ex:stepIndex 7 .
```

La trazabilidad no es, por tanto, un añadido de observabilidad externa, sino una propiedad interna del propio estado simbólico. El proceso de deliberación deja huella en el grafo y puede inspeccionarse retrospectivamente sin necesidad de reconstruirlo a partir de logs dispersos o heurísticas ex post.

### 4.3.6. Qué demuestra esta ejecución y qué no demuestra todavía

La ejecución analizada permite sostener varias conclusiones arquitectónicas. En primer lugar, confirma que el estado deliberativo de CogMate no reside en el contexto efímero del modelo, sino en una estructura ontológica explícita que evoluciona a lo largo del proceso. En segundo lugar, muestra que la interfaz neural-simbólica no es meramente declarativa, sino operativa: el modelo genera efectos epistémicos que pasan a formar parte del workbench y pueden ser reexaminados por el planificador. En tercer lugar, ilustra que el ciclo de control no es lineal ni puramente reactivo, sino revisable: el sistema puede adquirir nueva evidencia, sintetizarla, detectar conflicto, reconsiderar y solo entonces cerrar.

Al mismo tiempo, esta evidencia debe interpretarse con precisión. Una traza individual no prueba todavía superioridad experimental, robustez general ni eficiencia comparativa. Lo que sí prueba es algo metodológicamente previo: que las propiedades arquitectónicas defendidas en el diseño conceptual son observables en el funcionamiento real del sistema. En este sentido, la ejecución cumple una función intermedia y necesaria dentro del argumento de la tesis: mostrar que CogMate no es solo una propuesta bien formulada, sino una arquitectura efectivamente realizada.

### 4.3.7. Discusión: por qué esta materialización importa

Desde la perspectiva de este trabajo, el valor de la ejecución no se agota en que produzca una respuesta razonable sobre hipotecas. Su importancia radica en que deja ver una diferencia de naturaleza frente a arquitecturas que dependen exclusivamente del contexto del LLM. En una arquitectura puramente contextual, sería difícil identificar con precisión qué subpreguntas se han abierto, qué hipótesis han sido refutadas, qué evidencia contradice a cuál, qué gap sigue bloqueando una conclusión o por qué el sistema consideró resuelto un conflicto. Aquí, en cambio, cada una de esas relaciones tiene existencia formal en el grafo.

Eso permite afirmar que la arquitectura no solo organiza mejor la implementación, sino que hace posible un tipo distinto de agente: un agente cuyo razonamiento es parcialmente externo a la red neuronal, inspeccionable, verificable y corregible. Esa es, en último término, la tesis que esta sección quería hacer visible a través de una ejecución concreta. El capítulo siguiente abordará ya la cuestión complementaria: si esas propiedades, además de realizables, producen ventajas observables frente a baselines más simples.
