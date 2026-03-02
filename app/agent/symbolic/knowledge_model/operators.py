"""
Registro de Operadores (Acciones) disponibles para el agente simbólico.
Cada operador define precondiciones (SPARQL), argumentos y cómo proyectar el resultado al grafo.
"""
from __future__ import annotations
from .schema import ControlFact, CrossReferenceRule, GraphTemplate, InputBinding, LiftingRule, OperatorSpec


OPERATORS = [

    OperatorSpec(
        id="ExtractInvestorProfile",
        description="Extrae el perfil de inversor del texto del usuario.",
        tool_name="parse_investor_profile",

        # Precondición: Hay mensaje del usuario Y no hay perfil en la sesión.
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx ex:latestUserMessage ?m .
                ?m ex:text ?msg .
                FILTER NOT EXISTS { ?s ex:hasProfile ?p }
            }
        """,

        # Args: texto crudo del usuario
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?msg WHERE {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx ex:latestUserMessage ?m .
                ?m ex:text ?msg .
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="msg", arg_name="user_text", strategy="FIRST")
        ],

        # Lifting: crear InvestorProfile anclado a la sesión
        output_template=GraphTemplate(
            root_class="fin:InvestorProfile",
            session_link_predicate="ex:hasProfile",
            attributes=[
                LiftingRule(json_path="risk_level", ontology_predicate="fin:riskLevel"),
                LiftingRule(json_path="time_horizon_years", ontology_predicate="fin:timeHorizon", data_type="integer"),
                LiftingRule(json_path="liquidity_needs", ontology_predicate="fin:liquidityNeeds"),
                LiftingRule(json_path="experience_level", ontology_predicate="fin:experienceLevel")
            ]
        ),
        control_effect=ControlFact(predicate="ex:profileReady", value=True),
    ),

    # ---------------------------------------------------------
    # OP 2: Planificación / Estrategia
    # ---------------------------------------------------------
    # Lee:   fin:InvestorProfile (riesgo, horizonte, liquidez)
    # Escribe: fin:QuantitativeStrategy → sesión
    # ---------------------------------------------------------
    OperatorSpec(
        id="FormulateStrategy",
        description="Traduce el perfil abstracto en reglas numéricas de filtrado.",
        tool_name="create_quant_strategy",

        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasProfile ?p .
                FILTER NOT EXISTS {
                    ?s ex:hasStrategy ?st .
                    ?st fin:targetMaxPE ?pe .
                    ?st fin:targetMinCap ?cap .
                }
            }
        """,

        # Args: atributos del perfil como JSON sintético
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?profile_json WHERE {
                ?s ex:hasProfile ?p .
                OPTIONAL { ?p fin:riskLevel ?risk }
                OPTIONAL { ?p fin:timeHorizon ?horizon }
                OPTIONAL { ?p fin:liquidityNeeds ?liq }
                BIND(CONCAT(
                    '{"risk_level": "', COALESCE(?risk, "medium"), '", ',
                    '"time_horizon_years": ', COALESCE(STR(?horizon), "5"), ', ',
                    '"liquidity_needs": "', COALESCE(?liq, "medium"), '"}'
                ) as ?profile_json)
            }
        """,
        inputs=[
            InputBinding(query_variable="profile_json", arg_name="profile_json")
        ],

        # Lifting: crear QuantitativeStrategy anclada a la sesión
        output_template=GraphTemplate(
            root_class="fin:QuantitativeStrategy",
            session_link_predicate="ex:hasStrategy",
            attributes=[
                LiftingRule(json_path="max_pe", ontology_predicate="fin:targetMaxPE", data_type="decimal"),
                LiftingRule(json_path="min_market_cap", ontology_predicate="fin:targetMinCap", data_type="integer"),
                LiftingRule(json_path="sector", ontology_predicate="fin:targetSector"),
                LiftingRule(json_path="rationale", ontology_predicate="fin:rationale")
            ]
        ),
        control_effect=ControlFact(predicate="ex:strategyReady", value=True),
    ),

    # ---------------------------------------------------------
    # OP 3: Percepción / Screening (Build Universe)
    # ---------------------------------------------------------
    # Lee:   fin:QuantitativeStrategy (PE, Cap, Sector)
    # Escribe: fin:Company → WorkingSet
    # ---------------------------------------------------------
    OperatorSpec(
        id="BuildUniverse",
        description="Busca empresas que cumplan la estrategia.",
        tool_name="screen_companies",

        # Precondición: hay estrategia Y el WorkingSet está vacío.
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasStrategy ?st .
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx a fin:DeliberativeContext .
                FILTER NOT EXISTS { ?ctx fin:workingSet ?ws . ?ws fin:includes ?c . }
            }
        """,

        # Args: límites de la estrategia
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?pe ?cap ?sec (3 AS ?limit) WHERE {
                ?s ex:hasStrategy ?st .
                ?s ex:hasDeliberativeContext ?ctx .
                OPTIONAL { ?st fin:targetMaxPE ?pe }
                OPTIONAL { ?st fin:targetMinCap ?cap }
                OPTIONAL { ?st fin:targetSector ?sec }
            }
        """,
        inputs=[
            InputBinding(query_variable="pe", arg_name="max_pe"),
            InputBinding(query_variable="cap", arg_name="min_market_cap"),
            InputBinding(query_variable="sec", arg_name="sector"),
            InputBinding(query_variable="limit", arg_name="limit", strategy="FIRST")
        ],

        output_template=GraphTemplate(
            root_class="fin:Company",
            id_strategy="stable",
            workingset_link=True,
            attributes=[
                LiftingRule(json_path="symbol", ontology_predicate="fin:ticker"),
                LiftingRule(json_path="sector", ontology_predicate="fin:inSector",
                            value_kind="entity_ref", entity_class="fin:SectorIndustry"),
                LiftingRule(json_path="description", ontology_predicate="rdfs:comment")
            ]
        ),
        control_effect=ControlFact(predicate="ex:universePopulated", value=True),
    ),

    # ---------------------------------------------------------
    # OP 4: Web Intelligence (Búsqueda Externa)              ⚡
    # ---------------------------------------------------------
    # PARALELO con OP5: ambos se desbloquean tras OP3.
    # No depende de OP5 ni viceversa.
    #
    # Lee:   fin:Company del WorkingSet (sin NewsItem)
    # Escribe: fin:NewsItem → vinculado a Company
    # ---------------------------------------------------------
    OperatorSpec(
        id="WebSearchCompany",
        description="Busca noticias recientes de la empresa usando Tavily y las guarda en el grafo.",
        tool_name="web_search_company",

        extraction_mode="none",
        staging_on_fail=True,

        # Precondición: hay empresa en WS sin noticias vinculadas.
        # Independiente de la existencia de métricas (OP5).
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                ?c a fin:Company ; fin:ticker ?ticker .
                FILTER NOT EXISTS { ?news fin:aboutEntity ?c ; a fin:NewsItem }
            }
        """,

        # Args: ticker de UNA empresa sin noticias
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?ticker ?company_name WHERE {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                ?c a fin:Company ; fin:ticker ?ticker .
                OPTIONAL { ?c fin:companyName ?company_name }
                FILTER NOT EXISTS { ?news fin:aboutEntity ?c ; a fin:NewsItem }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="ticker", arg_name="ticker", strategy="FIRST"),
            InputBinding(query_variable="company_name", arg_name="company_name", strategy="COALESCE")
        ],

        output_template=GraphTemplate(
            root_class="fin:NewsItem",
            id_fields=["url"],
            id_strategy="stable",
            cross_references=[
                CrossReferenceRule(
                    source_predicate="fin:ticker",
                    lookup_class="fin:Company",
                    lookup_predicate="fin:ticker",
                    link_predicate="fin:aboutEntity"
                )
            ],
            attributes=[
                LiftingRule(json_path="title", ontology_predicate="rdfs:label"),
                LiftingRule(json_path="url", ontology_predicate="fin:sourceUrl"),
                LiftingRule(json_path="content", ontology_predicate="rdfs:comment"),
                LiftingRule(json_path="score", ontology_predicate="fin:confidence", data_type="decimal"),
                LiftingRule(json_path="ticker", ontology_predicate="fin:ticker")
            ]
        ),
        control_effect=ControlFact(predicate="ex:searchResultsReady", value=True),
    ),

    # ---------------------------------------------------------
    # OP 5: Análisis / Métricas (Populate Data)               ⚡
    # ---------------------------------------------------------
    OperatorSpec(
        id="AnalyzeUniverse",
        description="Calcula métricas detalladas para el universo seleccionado.",
        tool_name="analyze_universe_metrics",

        # Precondición: hay empresas en WS sin métricas vinculadas.
        # Independiente de la existencia de noticias (OP4).
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                FILTER NOT EXISTS { ?obs fin:aboutEntity ?c ; a fin:MarketMetric }
            }
        """,

        # Args: TODOS los tickers del WorkingSet
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?ticker WHERE {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                ?c fin:ticker ?ticker .
            }
        """,
        inputs=[
            InputBinding(query_variable="ticker", arg_name="tickers", strategy="ALL")
        ],

        output_template=GraphTemplate(
            root_class="fin:MarketMetric",
            id_fields=["symbol", "metric_name"],
            cross_references=[
                CrossReferenceRule(
                    source_predicate="fin:ticker",
                    lookup_class="fin:Company",
                    lookup_predicate="fin:ticker",
                    link_predicate="fin:aboutEntity"
                )
            ],
            attributes=[
                LiftingRule(json_path="metric_name", ontology_predicate="fin:observedMetric"),
                LiftingRule(json_path="value", ontology_predicate="fin:metricValue", data_type="decimal"),
                LiftingRule(json_path="symbol", ontology_predicate="fin:ticker")
            ]
        ),
        control_effect=ControlFact(predicate="ex:metricsReady", value=True),
    ),

    # ---------------------------------------------------------
    # OP 6: Articulación / Tesis Final                        🔓
    # ---------------------------------------------------------
    OperatorSpec(
        id="ResolveFocusEntity",
        description="Crea o asegura una empresa focal en el WorkingSet para el ticker del goal activo.",
        tool_name="resolve_focus_entity",
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g ;
                     fin:workingSet ?ws .
                ?g fin:goalType ?goalType ;
                   fin:goalState ?state ;
                   ex:focusTicker ?ticker .
                FILTER(STR(?goalType) = "ExplainCompany")
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                FILTER NOT EXISTS {
                    ?ws fin:includes ?c .
                    ?c a fin:Company ; fin:ticker ?existingTicker .
                    FILTER(UCASE(STR(?existingTicker)) = UCASE(STR(?ticker)))
                }
            }
        """,
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?ticker WHERE {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalType ?goalType ;
                   fin:goalState ?state ;
                   ex:focusTicker ?ticker .
                FILTER(STR(?goalType) = "ExplainCompany")
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="ticker", arg_name="ticker", strategy="FIRST"),
        ],
        output_template=GraphTemplate(
            root_class="fin:Company",
            id_strategy="stable",
            workingset_link=True,
            attributes=[
                LiftingRule(json_path="symbol", ontology_predicate="fin:ticker"),
                LiftingRule(json_path="company_name", ontology_predicate="fin:companyName"),
                LiftingRule(json_path="sector", ontology_predicate="fin:inSector", value_kind="entity_ref", entity_class="fin:SectorIndustry"),
                LiftingRule(json_path="description", ontology_predicate="rdfs:comment"),
            ]
        )
    ),

    OperatorSpec(
        id="AnswerDirectly",
        description="Genera un borrador de respuesta directa usando el mensaje del usuario.",
        tool_name="answer_directly",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g ;
                     ex:latestUserMessage ?m .
                ?m ex:text ?msg .
                ?g fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                FILTER NOT EXISTS {
                    ?d a fin:AgentResponse ; fin:answerStatus ?draftStatus .
                    FILTER(STR(?draftStatus) = "Draft")
                }
            }
        """,
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?msg ?goal_type ?params_json ?activation_summary ?artifact_type ?sections_spec WHERE {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g ;
                     ex:latestUserMessage ?m .
                ?m ex:text ?msg .
                ?g fin:goalType ?goal_type ;
                   fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                OPTIONAL { ?g ex:paramsJSON ?params_json }
                OPTIONAL { ?ctx ex:activationSummary ?activation_summary }
                OPTIONAL {
                    ?ctx fin:activeArtifact ?art .
                    ?art ex:artifactTypeId ?artifact_type .
                    OPTIONAL {
                        SELECT (GROUP_CONCAT(
                            CONCAT(?sec_id, "::", ?sec_label, "::", STR(?sec_required), "::", ?sec_status);
                            separator=" || "
                        ) AS ?sections_spec)
                        WHERE {
                            ?s2 a ex:Session ; ex:hasDeliberativeContext ?ctx2 .
                            ?ctx2 fin:activeArtifact ?art2 .
                            ?art2 ex:hasSection ?sec .
                            ?sec ex:sectionId ?sec_id ;
                                 ex:sectionLabel ?sec_label ;
                                 ex:sectionRequired ?sec_required ;
                                 ex:sectionStatus ?sec_status .
                        }
                    }
                }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="msg", arg_name="user_text", strategy="FIRST"),
            InputBinding(query_variable="goal_type", arg_name="goal_type", strategy="FIRST"),
            InputBinding(query_variable="params_json", arg_name="goal_params_json", strategy="COALESCE"),
            InputBinding(query_variable="activation_summary", arg_name="activation_summary", strategy="COALESCE"),
            InputBinding(query_variable="artifact_type", arg_name="artifact_type", strategy="COALESCE"),
            InputBinding(query_variable="sections_spec", arg_name="sections_spec", strategy="COALESCE"),
        ],
        output_template=GraphTemplate(
            root_class="fin:AgentResponse",
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:answerContent"),
                LiftingRule(json_path="status", ontology_predicate="fin:answerStatus"),
                LiftingRule(json_path="response_type", ontology_predicate="fin:responseType"),
            ],
        ),
        merge_policy="workbench",
        control_effect=ControlFact(predicate="ex:draftReady", value=True),
    ),

    OperatorSpec(
        id="ResearchTopic",
        description=(
            "Busca informacion externa general sobre el tema del usuario "
            "y la proyecta como evidencia inicial."
        ),
        tool_name="web_search_general",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g ;
                     ex:latestUserMessage ?m .
                ?m ex:text ?msg .
                ?g fin:goalType ?goalType ;
                   fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                FILTER(STR(?goalType) = "AnswerUser")
                FILTER NOT EXISTS { ?n a fin:NewsItem . }
            }
        """,
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?msg ?summary WHERE {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx ex:latestUserMessage ?m .
                ?m ex:text ?msg .
                OPTIONAL { ?ctx ex:activationSummary ?summary }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="msg", arg_name="query", strategy="FIRST"),
            InputBinding(query_variable="summary", arg_name="intent_summary", strategy="COALESCE"),
        ],
        output_template=GraphTemplate(
            root_class="fin:NewsItem",
            id_fields=["url", "title"],
            id_strategy="stable",
            attributes=[
                LiftingRule(json_path="title", ontology_predicate="rdfs:label"),
                LiftingRule(json_path="url", ontology_predicate="fin:sourceUrl"),
                LiftingRule(json_path="content", ontology_predicate="rdfs:comment"),
                LiftingRule(json_path="score", ontology_predicate="fin:confidence", data_type="decimal"),
                LiftingRule(json_path="query", ontology_predicate="ex:summary"),
            ],
        ),
        merge_policy="workbench",
        control_effect=ControlFact(predicate="ex:searchResultsReady", value=True),
        expected_effects=[
            "Produces NewsItem nodes with external evidence in workbench.",
            "Enables Synthesize to incorporate external data into drafts.",
        ],
        tags=["enrichment", "general", "web"],
    ),

    OperatorSpec(
        id="WebSearchGeneral",
        description="Segunda ronda de busqueda general para refinar un borrador existente.",
        tool_name="web_search_general",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx ex:latestUserMessage ?m .
                ?m ex:text ?msg .
                ?d a fin:AgentResponse ; fin:answerStatus "Draft" .
                ?n a fin:NewsItem .
                FILTER NOT EXISTS {
                    ?a a fin:AgentResponse ; fin:answerStatus ?status .
                    FILTER(STR(?status) = "Delivered")
                }
            }
        """,
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?msg ?activation_summary ?params_json WHERE {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx ex:latestUserMessage ?m .
                ?m ex:text ?msg .
                OPTIONAL { ?ctx ex:activationSummary ?activation_summary }
                OPTIONAL {
                    ?ctx fin:activeGoals ?g .
                    ?g fin:goalState ?state ;
                       ex:paramsJSON ?params_json .
                    FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="msg", arg_name="query", strategy="FIRST"),
            InputBinding(query_variable="activation_summary", arg_name="activation_summary", strategy="COALESCE"),
            InputBinding(query_variable="params_json", arg_name="goal_params_json", strategy="COALESCE"),
        ],
        output_template=GraphTemplate(
            root_class="fin:NewsItem",
            id_fields=["url", "title"],
            id_strategy="stable",
            attributes=[
                LiftingRule(json_path="title", ontology_predicate="rdfs:label"),
                LiftingRule(json_path="url", ontology_predicate="fin:sourceUrl"),
                LiftingRule(json_path="content", ontology_predicate="rdfs:comment"),
                LiftingRule(json_path="score", ontology_predicate="fin:confidence", data_type="decimal"),
                LiftingRule(json_path="query", ontology_predicate="ex:summary"),
            ],
        ),
        merge_policy="workbench",
        control_effect=ControlFact(predicate="ex:searchResultsReady", value=True),
    ),

    OperatorSpec(
        id="DeepResearchTopic",
        description=(
            "Realiza una busqueda web focalizada para cubrir secciones faltantes "
            "del artefacto en construccion."
        ),
        tool_name="web_search_focused",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?d a fin:AgentResponse ; fin:answerStatus "Draft" .
                ?ctx fin:activeArtifact ?art .
                ?art ex:hasSection ?sec .
                ?sec ex:sectionStatus "pending" ;
                     ex:sectionRequired true .
                FILTER NOT EXISTS {
                    ?a a fin:AgentResponse ; fin:answerStatus ?finalStatus .
                    FILTER(STR(?finalStatus) = "Delivered")
                }
            }
        """,
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?msg ?draft_content ?pending_sections WHERE {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx ex:latestUserMessage ?m .
                ?m ex:text ?msg .
                OPTIONAL {
                    ?d a fin:AgentResponse ;
                       fin:answerStatus "Draft" ;
                       fin:answerContent ?draft_content .
                }
                OPTIONAL {
                    SELECT (GROUP_CONCAT(?sec_label; separator=", ") AS ?pending_sections)
                    WHERE {
                        ?s2 a ex:Session ; ex:hasDeliberativeContext ?ctx2 .
                        ?ctx2 fin:activeArtifact ?art2 .
                        ?art2 ex:hasSection ?sec .
                        ?sec ex:sectionStatus "pending" ;
                             ex:sectionRequired true ;
                             ex:sectionLabel ?sec_label .
                    }
                }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="msg", arg_name="user_text", strategy="FIRST"),
            InputBinding(query_variable="draft_content", arg_name="draft_content", strategy="COALESCE"),
            InputBinding(query_variable="pending_sections", arg_name="pending_sections", strategy="COALESCE"),
        ],
        output_template=GraphTemplate(
            root_class="fin:NewsItem",
            id_fields=["url", "title"],
            id_strategy="stable",
            attributes=[
                LiftingRule(json_path="title", ontology_predicate="rdfs:label"),
                LiftingRule(json_path="url", ontology_predicate="fin:sourceUrl"),
                LiftingRule(json_path="content", ontology_predicate="rdfs:comment"),
                LiftingRule(json_path="score", ontology_predicate="fin:confidence", data_type="decimal"),
            ],
        ),
        merge_policy="workbench",
        control_effect=ControlFact(predicate="ex:searchResultsReady", value=True),
        expected_effects=[
            "Adds focused evidence to fill gaps in pending artifact sections.",
            "Enables Synthesize to complete remaining sections.",
        ],
        tags=["enrichment", "general", "web", "refinement"],
    ),

    OperatorSpec(
        id="Synthesize",
        description="Sintetiza borradores y evidencia disponible en un nuevo borrador estructurado.",
        tool_name="synthesize_answer",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g ;
                     ex:latestUserMessage ?m .
                ?m ex:text ?msg .
                ?g fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                {
                    ?d a fin:AgentResponse ; fin:answerStatus ?draftStatus .
                    FILTER(STR(?draftStatus) = "Draft")
                } UNION {
                    ?n a fin:NewsItem .
                }
                FILTER NOT EXISTS {
                    ?a a fin:AgentResponse ; fin:answerStatus ?status .
                    FILTER(STR(?status) = "Delivered")
                }
            }
        """,
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            SELECT ?msg ?goal_type ?params_json ?draft_content ?response_type ?evidence_json ?artifact_type ?sections_spec WHERE {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx ex:latestUserMessage ?m .
                ?m ex:text ?msg .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalType ?goal_type ;
                   fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                OPTIONAL { ?g ex:paramsJSON ?params_json }
                OPTIONAL {
                    ?d a fin:AgentResponse ;
                       fin:answerStatus ?draftStatus ;
                       fin:answerContent ?draft_content ;
                       fin:responseType ?response_type .
                    FILTER(STR(?draftStatus) = "Draft")
                }
                OPTIONAL {
                    SELECT (GROUP_CONCAT(CONCAT(COALESCE(STR(?title), ""), " ", COALESCE(STR(?url), ""), " ", COALESCE(STR(?content), "")); separator=" || ") AS ?evidence_json)
                    WHERE {
                        ?news a fin:NewsItem .
                        OPTIONAL { ?news rdfs:label ?title }
                        OPTIONAL { ?news fin:sourceUrl ?url }
                        OPTIONAL { ?news rdfs:comment ?content }
                    }
                }
                OPTIONAL {
                    ?ctx fin:activeArtifact ?art .
                    ?art ex:artifactTypeId ?artifact_type .
                    OPTIONAL {
                        SELECT (GROUP_CONCAT(
                            CONCAT(?sec_id, "::", ?sec_label, "::", STR(?sec_required), "::", ?sec_status);
                            separator=" || "
                        ) AS ?sections_spec)
                        WHERE {
                            ?s3 a ex:Session ; ex:hasDeliberativeContext ?ctx3 .
                            ?ctx3 fin:activeArtifact ?art3 .
                            ?art3 ex:hasSection ?sec .
                            ?sec ex:sectionId ?sec_id ;
                                 ex:sectionLabel ?sec_label ;
                                 ex:sectionRequired ?sec_required ;
                                 ex:sectionStatus ?sec_status .
                        }
                    }
                }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="msg", arg_name="user_text", strategy="FIRST"),
            InputBinding(query_variable="goal_type", arg_name="goal_type", strategy="FIRST"),
            InputBinding(query_variable="params_json", arg_name="goal_params_json", strategy="COALESCE"),
            InputBinding(query_variable="draft_content", arg_name="draft_content", strategy="COALESCE"),
            InputBinding(query_variable="response_type", arg_name="response_type", strategy="COALESCE"),
            InputBinding(query_variable="evidence_json", arg_name="evidence_json", strategy="COALESCE"),
            InputBinding(query_variable="artifact_type", arg_name="artifact_type", strategy="COALESCE"),
            InputBinding(query_variable="sections_spec", arg_name="sections_spec", strategy="COALESCE"),
        ],
        output_template=GraphTemplate(
            root_class="fin:AgentResponse",
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:answerContent"),
                LiftingRule(json_path="status", ontology_predicate="fin:answerStatus"),
                LiftingRule(json_path="response_type", ontology_predicate="fin:responseType"),
            ],
            nested_objects={
                "sections_updated": GraphTemplate(
                    root_class="ex:ArtifactSection",
                    id_fields=["id"],
                    id_strategy="stable",
                    attributes=[
                        LiftingRule(json_path="id", ontology_predicate="ex:sectionId"),
                        LiftingRule(json_path="status", ontology_predicate="ex:sectionStatus")
                    ]
                )
            }
        ),
        merge_policy="workbench",
        control_effect=ControlFact(predicate="ex:draftReady", value=True),
    ),

    OperatorSpec(
        id="StructureResponse",
        description=(
            "Reestructura un borrador existente segun el schema del artifact type activo. "
            "Organiza el contenido en secciones e identifica gaps."
        ),
        tool_name="structure_response",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
                ?d a fin:AgentResponse ;
                   fin:answerStatus ?status ;
                   fin:answerContent ?content .
                FILTER(STR(?status) = "Draft")
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeArtifact ?art .
                ?art ex:hasSection ?sec .
                FILTER NOT EXISTS {
                    ?a a fin:AgentResponse ; fin:answerStatus ?finalStatus .
                    FILTER(STR(?finalStatus) = "Delivered")
                }
            }
        """,
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?draft_content ?artifact_type ?sections_spec WHERE {
                ?d a fin:AgentResponse ;
                   fin:answerStatus ?draftStatus ;
                   fin:answerContent ?draft_content .
                FILTER(STR(?draftStatus) = "Draft")
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeArtifact ?art .
                ?art ex:artifactTypeId ?artifact_type .
                {
                    SELECT (GROUP_CONCAT(
                        CONCAT(?sec_id, "::", ?sec_label, "::", STR(?sec_required), "::", ?sec_status);
                        separator=" || "
                    ) AS ?sections_spec)
                    WHERE {
                        ?s2 a ex:Session ; ex:hasDeliberativeContext ?ctx2 .
                        ?ctx2 fin:activeArtifact ?art2 .
                        ?art2 ex:hasSection ?sec .
                        ?sec ex:sectionId ?sec_id ;
                             ex:sectionLabel ?sec_label ;
                             ex:sectionRequired ?sec_required ;
                             ex:sectionStatus ?sec_status .
                    }
                }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="draft_content", arg_name="draft_content", strategy="FIRST"),
            InputBinding(query_variable="artifact_type", arg_name="artifact_type", strategy="FIRST"),
            InputBinding(query_variable="sections_spec", arg_name="sections_spec", strategy="FIRST"),
        ],
        output_template=GraphTemplate(
            root_class="fin:AgentResponse",
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:answerContent"),
                LiftingRule(json_path="status", ontology_predicate="fin:answerStatus"),
                LiftingRule(json_path="response_type", ontology_predicate="fin:responseType"),
            ],
            nested_objects={
                "sections_updated": GraphTemplate(
                    root_class="ex:ArtifactSection",
                    id_fields=["id"],
                    id_strategy="stable",
                    attributes=[
                        LiftingRule(json_path="id", ontology_predicate="ex:sectionId"),
                        LiftingRule(json_path="status", ontology_predicate="ex:sectionStatus")
                    ]
                )
            }
        ),
        merge_policy="workbench",
        control_effect=ControlFact(predicate="ex:sectionsStructured", value=True),
        expected_effects=[
            "Replaces unstructured draft with section-organized draft.",
            "Updates artifact section statuses from pending to filled when possible.",
            "Enables FinalizeAnswer to produce terminal artifact.",
        ],
        tags=["synthesis", "structure", "general"],
    ),

    OperatorSpec(
        id="FinalizeAnswer",
        description="Produce el artefacto terminal de respuesta y lo vincula a la sesion.",
        tool_name="finalize_answer",
        precondition="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            ASK {
                ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                ?d a fin:AgentResponse ; fin:answerStatus ?draftStatus .
                FILTER(STR(?draftStatus) = "Draft")
                OPTIONAL {
                    ?ctx fin:activeArtifact ?art .
                    ?art ex:hasSection ?reqSec .
                    ?reqSec ex:sectionRequired true .
                }
                FILTER NOT EXISTS {
                    ?ctx fin:activeArtifact ?art2 .
                    ?art2 ex:hasSection ?sec .
                    ?sec ex:sectionRequired true ;
                         ex:sectionStatus "pending" .
                }
                FILTER NOT EXISTS {
                    ?s a ex:Session ; ex:hasAnswer ?a .
                    ?a a fin:AgentResponse ; fin:answerStatus ?status .
                    FILTER(STR(?status) = "Delivered")
                }
            }
        """,
        argument_query="""
            PREFIX ex: <http://fin-agent.org/memory/>
            PREFIX fin: <http://fin-agent.org/ontology/>
            SELECT ?draft_content ?response_type ?artifact_type WHERE {
                ?d a fin:AgentResponse ;
                   fin:answerStatus ?draftStatus ;
                   fin:answerContent ?draft_content .
                OPTIONAL { ?d fin:responseType ?response_type }
                OPTIONAL {
                    ?s a ex:Session ; ex:hasDeliberativeContext ?ctx .
                    ?ctx fin:activeArtifact ?art .
                    ?art ex:artifactTypeId ?artifact_type .
                }
                FILTER(STR(?draftStatus) = "Draft")
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="draft_content", arg_name="draft_content", strategy="FIRST"),
            InputBinding(query_variable="response_type", arg_name="response_type", strategy="COALESCE"),
            InputBinding(query_variable="artifact_type", arg_name="artifact_type", strategy="COALESCE"),
        ],
        output_template=GraphTemplate(
            root_class="fin:AgentResponse",
            session_link_predicate="ex:hasAnswer",
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:answerContent"),
                LiftingRule(json_path="status", ontology_predicate="fin:answerStatus"),
                LiftingRule(json_path="response_type", ontology_predicate="fin:responseType"),
            ],
        ),
        merge_policy="world",
        control_effect=ControlFact(predicate="ex:finalAnswerReady", value=True),
    ),

    OperatorSpec(
        id="AskClarifyingQuestion",
        description="Genera una pregunta clarificadora cuando falta contexto para avanzar.",
        tool_name="ask_clarifying_question",
        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalType ?goalType ;
                   fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
            }
        """,
        argument_query="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            SELECT ?goal_type ?msg ?activation_summary ?params_json WHERE {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalType ?goal_type ;
                   fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                OPTIONAL { ?ctx ex:latestUserMessage ?m . ?m ex:text ?msg . }
                OPTIONAL { ?ctx ex:activationSummary ?activation_summary }
                OPTIONAL { ?g ex:paramsJSON ?params_json }
            } LIMIT 1
        """,
        inputs=[
            InputBinding(query_variable="goal_type", arg_name="goal_type", strategy="FIRST"),
            InputBinding(query_variable="msg", arg_name="user_text", strategy="COALESCE"),
            InputBinding(query_variable="activation_summary", arg_name="activation_summary", strategy="COALESCE"),
            InputBinding(query_variable="params_json", arg_name="goal_params_json", strategy="COALESCE"),
        ],
        output_template=GraphTemplate(
            root_class="fin:Question",
            attributes=[
                LiftingRule(json_path="question", ontology_predicate="rdfs:comment"),
            ]
        ),
        merge_policy="workbench"
    ),

    OperatorSpec(
        id="GenerateThesis",
        description="Genera el documento final de tesis de inversión.",
        tool_name="materialize_and_generate_thesis",

        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:workingSet ?ws .
                ?ws fin:includes ?c .
                ?c a fin:Company .
                # Al menos UN dato de enriquecimiento (métrica O noticia)
                {
                    ?enrich a fin:MarketMetric ;
                            fin:aboutEntity ?c .
                }
                UNION
                {
                    ?enrich a fin:NewsItem ;
                            fin:aboutEntity ?c .
                }
                # No hay tesis finalizada
                FILTER NOT EXISTS {
                    ?t a fin:InvestmentThesis ;
                       fin:thesisStatus ?status .
                    FILTER(STR(?status) = "Finalized")
                }
            }
        """,

        # Args: query dummy — la herramienta materializa el grafo internamente
        argument_query="SELECT ?dummy WHERE { BIND('true' as ?dummy) }",
        inputs=[],

        # Lifting: crear InvestmentThesis anclada a la sesión
        output_template=GraphTemplate(
            root_class="fin:InvestmentThesis",
            session_link_predicate="ex:hasThesis",
            attributes=[
                LiftingRule(json_path="content", ontology_predicate="fin:thesisContent"),
                LiftingRule(json_path="status", ontology_predicate="fin:thesisStatus")
            ]
        )
    )
]
