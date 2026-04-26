Capítulo 1.  Introducción
  1.1  De los modelos generativos a los agentes que actúan
  1.2  La paradoja: acción competente sin deliberación explícita
  1.3  Máquinas como socios de pensamiento
  1.4  Deliberación en sentido fuerte
  1.5  Problema de investigación
  1.6  Hipótesis arquitectónica
  1.7  Objetivos del trabajo
  1.8  Contribuciones
  1.9  Alcance y limitaciones
  1.10 Estructura del documento

Capítulo 2.  Estado del arte y posicionamiento arquitectónico
  2.1  El giro agentivo de los LLM
  2.2  Contexto, memoria y trazas: el límite del estado implícito
  2.3  Deliberación como operación sobre estado explícito
  2.4  Planificación y decisión secuencial sobre estados
  2.5  Inteligencia neuro-simbólica y control durante el razonamiento
  2.6  De conceptos neuro-simbólicos perceptivos a conceptos epistémicos
  2.7  Abducción y validación simbólica de propuestas neuronales
  2.8  Grafos semánticos como sustrato del estado deliberativo
  2.9  Hueco de investigación y posicionamiento de CogMate

Capítulo 3.  Diseño arquitectónico de CogMate
  [Pilar I — Estado deliberativo]
  3.1  El workbench como estructura de estado
  3.2  El vocabulario epistémico: conceptos mínimos para deliberar
  [Pilar II — Interfaz neural-simbólica]
  3.3  El problema de la interfaz
  3.4  Flujo neural→simbólico: propuesta, validación y grounding
  3.5  Flujo simbólico→neural: presión abductiva del estado
  [Pilar III — Ciclo formal de control]
  3.6  Los operadores como gramática de transformaciones deliberativas
  3.7  h(W): orientación heurística hacia el cierre
  3.8  Sufficiency(W): condición verificable de terminación
  3.9  El ciclo completo de deliberación
  3.10 Propiedades emergentes de la arquitectura

Capítulo 4.  Realización del ciclo deliberativo
  4.1  Condiciones previas e inicialización del estado
  4.2  Separación de roles e interfaz neural-simbólica en la traza
  4.3  Auditabilidad: la deliberación como grafo inspeccionable
  4.4  Planificación, corrección no monótona y terminación formal
  4.5  Alcance de la evidencia presentada

Capítulo 5.  Evaluación experimental        ← NUEVO
  5.1  Objetivos y enfoque de la evaluación
  5.2  Diseño de tareas deliberativas de referencia
  5.3  Baselines: ReAct y Chain-of-Thought
  5.4  Métricas de evaluación
        — Auditabilidad (cobertura del grafo epistémico)
        — Corrección no monótona (tasa de retractación)
        — Terminación formal (proporción de cierres por suficiencia vs. por límite)
        — Calidad de respuesta final (evaluación por LLM-judge o humana)
  5.5  Resultados por tarea y por métrica
  5.6  Análisis de casos: aciertos y fallos del ciclo
  5.7  Coste operativo: tokens, latencia y pasos de deliberación

Capítulo 6.  Discusión                       ← NUEVO
  6.1  Interpretación de los resultados
  6.2  Propiedades verificadas vs. propiedades parciales
  6.3  Límites de la arquitectura
        — Dependencia de la calidad del LLM en el grounding
        — Sensibilidad del diseño de h(W)
        — Coste computacional del ciclo simbólico
        — Representatividad del vocabulario epistémico mínimo
  6.4  Relación con el estado del arte: qué aporta CogMate y qué no reemplaza
  6.5  Líneas de trabajo futuro

Capítulo 7.  Conclusiones
  7.1  Síntesis del problema y la hipótesis
  7.2  Contribuciones realizadas
  7.3  Reflexión final

Referencias bibliográficas
Apéndices (opcional)
  A.  Ontología completa del workbench (TBox)
  B.  Trazas adicionales de ejecución
  C.  Prompts de los operadores deliberativos