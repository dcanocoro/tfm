import logging
from typing import Any, Optional, Dict
from app.agent.common.memory.belief import BeliefBase
from app.llm_client.llm_client import LLMClient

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

    def extract_initial_intent(self, user_text: str, recorder: Any = None) -> Dict[str, Any]:
        """
        Grounding Phase: 
        Uses LLM strictly to extract structured JSON data from natural language.
        No reasoning, just extraction.
        """
        prompt = (
            "You are a precise intent extractor for an investment assistant.\n"
            "Return valid JSON only.\n"
            "Format:\n"
            "{\n"
            "  \"intent_type\": \"AnswerUser\" | \"GenerateThesis\" | \"FullAnalysis\" | \"ExplainTicker\" | \"CompanyQuery\" | \"UpdateProfile\" | \"AdjustRisk\",\n"
            "  \"summary\": string,\n"
            "  \"risk_level\": \"High\" | \"Medium\" | \"Low\" | null,\n"
            "  \"sectors\": [\"Tech\", \"Healthcare\", ...],\n"
            "  \"investment_amount\": number | null,\n"
            "  \"ticker\": string | null\n"
            "}\n"
            "Rules:\n"
            "- If uncertain about intent_type, use \"AnswerUser\".\n"
            "- If a ticker/symbol is present, set ticker in uppercase.\n"
            f"User Text: {user_text}"
        )
        
        try:
            messages = [{"role": "user", "content": prompt}]
            observer = recorder.log_event if recorder else None
            response = self.llm_client.chat(messages, observer=observer)
            content = response['message'].content
            
            # Basic cleanup
            content = self._clean_sparql(content) # Reusing clean method for JSON too
            import json
            data = json.loads(content)
            data.setdefault("intent_type", "AnswerUser")
            data.setdefault("summary", user_text.strip()[:200] or "General inquiry")
            data.setdefault("sectors", [])
            if data.get("ticker"):
                data["ticker"] = str(data["ticker"]).upper()
            logger.info(f"Grounding Extraction: {data}")
            return data
            
        except Exception as e:
            logger.error(f"Grounding failed: {e}")
            ticker = None
            for token in user_text.replace("?", " ").replace(",", " ").split():
                if token.isalpha() and 1 <= len(token) <= 5 and token.upper() == token:
                    ticker = token
                    break
            return {
                "intent_type": "AnswerUser",
                "summary": user_text.strip()[:200] or "General inquiry",
                "risk_level": None,
                "sectors": [],
                "investment_amount": None,
                "ticker": ticker,
            }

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
