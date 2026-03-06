import logging
import re
from typing import Any, Optional, Dict

from app.agent.common.memory.belief import BeliefBase
from app.llm_client.llm_client import LLMClient
from app.agent.symbolic.knowledge_model import GOAL_SPECS, GoalActivation

logger = logging.getLogger(__name__)

class SemanticRetriever:
    """
    Component C: The Semantic Retriever
    Translates natural language directly into SPARQL using the BeliefBase schema.
    """
    def __init__(self, belief_base: BeliefBase, llm_client: LLMClient):
        self.belief_base = belief_base
        self.llm_client = llm_client

    def retrieve(self, user_query: str, recorder: Any = None) -> str:
        """
        1. Introspects schema.
        2. Prompts LLM for SPARQL.
        3. Executes SPARQL.
        4. Returns results.
        """
        # 1. Get Schema
        schema_summary = self.belief_base.get_schema_summary()
        logger.info(f"Schema Summary used for prompt:\n{schema_summary}")

        # 2. Prompt LLM
        system_prompt = (
            "You are an expert SPARQL generator. "
            "Given the following ontology schema:\n"
            f"{schema_summary}\n\n"
            "Write a valid SPARQL query to answer the user's question. "
            "Return ONLY the SPARQL query in a code block or plain text. "
            "Do not include explanations.\n"
            "rules:\n"
            "1. Prefixes are already assumed for standard namespaces (rdf, rdfs, owl, xsd). "
            "2. You MUST include 'PREFIX ex: <http://fin-agent.org/memory/>' and 'PREFIX user: <http://fin-agent.org/user/>' in your query.\n"
            "3. The current user is identified as 'user:Alex'. Use 'user:Alex' for queries about the user.\n"
            "4. STRICTLY use the predicates and classes defined in the Schema Summary above. Do NOT invent new predicates.\n"
            "   - Use 'ex:preferredRiskLevel' for risk tolerance.\n"
            "   - Use 'ex:ownsPortfolio' for ownership.\n"
            "5. If the user asks in Spanish (e.g., 'tiene cartera'), use the English schema equivalent (e.g., 'ex:ownsPortfolio')."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_query}
        ]

        try:
            observer = recorder.log_event if recorder else None
            response = self.llm_client.chat(messages, observer=observer)
            raw_content = response['message'].content
            
            logger.info(f"Response: {response}")
            logger.info(f'Response: {raw_content}')

            # 3. Clean and Execute
            sparql_query = self._clean_sparql(raw_content)
            logger.info(f"Generated SPARQL: {sparql_query}")
            
            if not sparql_query:
                return "Could not generate a valid SPARQL query."

            results = self.belief_base.execute_sparql(sparql_query)
            return results

        except Exception as e:
            logger.error(f"Retrieval failed: {e}")
            return f"Retrieval error: {e}"

    def activate_goal_from_input(self, user_text: str, recorder: Any = None) -> GoalActivation:
        """
        Grounding phase:
        Interprets natural language into a typed GoalActivation payload.
        """
        safe_text = (user_text or "").strip()
        if not safe_text:
            return GoalActivation(goal_id="AnswerUser", user_summary="", confidence=0.5)

        goal_options = ", ".join(sorted(GOAL_SPECS.keys()))
        prompt = (
            "You are a precise goal activator for an investment assistant.\n"
            "Return valid JSON only.\n"
            "Format:\n"
            "{\n"
            f"  \"goal_id\": one of [{goal_options}],\n"
            "  \"params\": object,\n"
            "  \"artifact_type\": string | null,\n"
            "  \"user_summary\": string,\n"
            "  \"confidence\": number between 0 and 1,\n"
            "  \"ambiguity_reason\": string | null,\n"
            "  \"entity\": string | null\n"
            "}\n"
            "Rules:\n"
            "- If uncertain, use goal_id='AnswerUser'.\n"
            "- If a ticker/symbol is present, include params.ticker in uppercase.\n"
            "- For 'entity': extract the single most salient named entity in the message "
            "  (company name, person, place, product, ticker). Use canonical form "
            "  (e.g. 'Apple', 'NVDA'). null if none present.\n"
            "- Keep params minimal and only include explicit user constraints.\n"
            f"User Text: {safe_text}"
        )

        try:
            messages = [{"role": "user", "content": prompt}]
            observer = recorder.log_event if recorder else None
            response = self.llm_client.chat(messages, observer=observer)
            content = response['message'].content

            content = self._clean_sparql(content)
            import json
            data = json.loads(content)

            activation = GoalActivation.model_validate(data)
            activation.goal_id = self._normalize_goal_id(activation.goal_id)
            activation.params = self._normalize_params(activation.params)
            activation.user_summary = (activation.user_summary or safe_text)[:200]
            activation.confidence = min(1.0, max(0.0, float(activation.confidence)))
            raw_entity = (activation.entity or "").strip()
            activation.entity = raw_entity if raw_entity else None
            logger.info("Goal activation extracted: %s", activation.model_dump())
            return activation

        except Exception as e:
            logger.error("Goal activation extraction failed: %s", e)
            return self._fallback_goal_activation(safe_text)

    def _fallback_goal_activation(self, user_text: str) -> GoalActivation:
        ticker = self._extract_ticker(user_text)
        lowered = user_text.lower()
        if ticker and any(token in lowered for token in ("explica", "explain", "empresa", "company")):
            return GoalActivation(
                goal_id="ExplainCompany",
                params={"ticker": ticker},
                artifact_type="CompanyOverview",
                user_summary=user_text[:200],
                confidence=0.6,
            )
        return GoalActivation(
            goal_id="AnswerUser",
            params={"ticker": ticker} if ticker else {},
            user_summary=user_text[:200],
            confidence=0.5,
        )

    def _extract_ticker(self, text: str) -> Optional[str]:
        tokens = re.findall(r"\b[A-Z]{1,5}\b", text or "")
        return tokens[0].upper() if tokens else None

    def _normalize_goal_id(self, raw_goal_id: str) -> str:
        normalized = re.sub(r"[\s_-]+", "", str(raw_goal_id or "")).lower()
        alias_map = {
            "thesisgenerated": "ThesisGenerated",
            "generatethesis": "ThesisGenerated",
            "fullanalysis": "ThesisGenerated",
            "explainticker": "ExplainCompany",
            "companyquery": "ExplainCompany",
            "explaincompany": "ExplainCompany",
            "companyoverview": "ExplainCompany",
            "updateprofile": "UpdateProfile",
            "adjustrisk": "UpdateProfile",
            "answeruser": "AnswerUser",
            "generalquery": "AnswerUser",
            "generalquestion": "AnswerUser",
            "profileready": "ProfileReady",
            "strategyready": "StrategyReady",
            "universeready": "UniverseReady",
            "enrichmentready": "EnrichmentReady",
        }
        mapped = alias_map.get(normalized)
        if mapped in GOAL_SPECS:
            return mapped
        return "AnswerUser"

    def _normalize_params(self, params: Dict[str, Any]) -> Dict[str, Any]:
        normalized = dict(params or {})
        ticker = normalized.get("ticker") or normalized.get("symbol")
        if ticker:
            normalized["ticker"] = str(ticker).upper()
        return normalized

    def _clean_sparql(self, raw_text: str) -> str:
        """Removes markdown code blocks and whitespace."""
        text = raw_text.strip()
        # Handle ```sparql ... ``` or just ``` ... ```
        if text.startswith("```"):
            lines = text.splitlines()
            # Remove first line (e.g. ```sparql) and last line (```)
            # Find the ending ```
            for i in range(len(lines) - 1, 0, -1):
                if lines[i].strip().startswith("```"):
                    lines = lines[1:i]
                    break
            else:
                # If only start exists (malformed), just drop the first line
                lines = lines[1:]
            
            text = "\n".join(lines)
            
        return text.strip()
