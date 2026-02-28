from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from app.agent.symbolic.knowledge_model import OperatorSpec
from app.agent.symbolic.validation import get_path, validate_canonical

logger = logging.getLogger(__name__)

# Max characters of raw input to send to LLM (â‰ˆ 3k tokens)
_MAX_INPUT_CHARS = 12_000


class SemanticExtractor:
    """Extracts canonical JSON from raw tool output, optionally via LLM.

    Parameters
    ----------
    llm_client : LLMClient
        The async LLM facade used for extraction calls.
    model : str
        Model to use for extraction (default from client).
    """

    def __init__(self, llm_client: Any, model: str = "gpt-4o-mini") -> None:
        self.llm_client = llm_client
        self.model = model

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def extract(
        self,
        raw_result_str: str,
        operator: OperatorSpec,
    ) -> Optional[Any]:
        """Extracts canonical JSON from *raw_result_str*.

        Returns
        -------
        dict | list[dict] | None
            Canonical data on success; ``None`` on unrecoverable failure.
        """
        mode = operator.extraction_mode

        # --- Fast path: no extraction needed ---
        if mode == "none":
            return self._try_json_parse(raw_result_str)

        # --- Hybrid / LLM: try JSON parse first ---
        if mode in ("hybrid", "llm"):
            parsed = self._try_json_parse(raw_result_str)

            # For hybrid: if it parsed AND passes required_fields â†’ use it
            if mode == "hybrid" and parsed is not None:
                vr = validate_canonical(parsed, operator.output_template)
                if vr.ok:
                    logger.info("Hybrid mode: raw output parsed as valid JSON â€” skipping LLM.")
                    return parsed

            # For pure LLM mode or hybrid that failed validation, always call LLM
            # But first: if it's pure "llm" mode and parsed ok, still send to LLM
            # because the raw output might be text that happened to JSON-parse
            # but doesn't match the schema at all.
            if mode == "hybrid" and parsed is None:
                logger.info("Hybrid mode: JSON parse failed â€” escalating to LLM extraction.")
            elif mode == "llm":
                logger.info("LLM extraction mode: calling LLM for structured extraction.")

            return await self._llm_extract(raw_result_str, operator)

        logger.warning("Unknown extraction_mode '%s' â€” falling back to JSON parse.", mode)
        return self._try_json_parse(raw_result_str)

    # ------------------------------------------------------------------
    # Internal â€” JSON parse
    # ------------------------------------------------------------------

    @staticmethod
    def _try_json_parse(raw: str) -> Optional[Any]:
        """Attempts to parse raw string as JSON."""
        try:
            cleaned = raw.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.replace("```json", "").replace("```", "").strip()
            return json.loads(cleaned)
        except (json.JSONDecodeError, TypeError):
            return None

    # ------------------------------------------------------------------
    # Internal â€” LLM extraction
    # ------------------------------------------------------------------

    async def _llm_extract(
        self,
        raw_result_str: str,
        operator: OperatorSpec,
        retry: int = 1,
    ) -> Optional[Any]:
        """Calls LLM to extract structured JSON from raw text.

        Uses one retry on parse failure.
        """
        prompt = self._build_prompt(raw_result_str, operator)
        messages = [
            {"role": "system", "content": self._system_prompt()},
            {"role": "user", "content": prompt},
        ]

        for attempt in range(1 + retry):
            try:
                response = await self.llm_client.achat(messages)
                content = response["message"].content
                parsed = self._try_json_parse(content)
                if parsed is not None:
                    logger.info("LLM extraction succeeded (attempt %d).", attempt + 1)
                    return parsed
                logger.warning(
                    "LLM extraction attempt %d: response not valid JSON (len=%d).",
                    attempt + 1, len(content) if content else 0,
                )
            except Exception as exc:
                logger.error("LLM extraction attempt %d failed: %s", attempt + 1, exc)

        logger.error("LLM extraction exhausted all retries for operator '%s'.", operator.id)
        return None

    # ------------------------------------------------------------------
    # Internal â€” prompt construction
    # ------------------------------------------------------------------

    @staticmethod
    def _system_prompt() -> str:
        return (
            "You are a structured data extractor. Your ONLY job is to read unstructured text "
            "and return a valid JSON object or array matching the requested schema.\n\n"
            "Rules:\n"
            "1. Return ONLY valid JSON â€” no markdown fences, no commentary.\n"
            "2. Do NOT invent URLs, dates, or numbers. If a value is missing, use null.\n"
            "3. If no relevant information can be extracted, return an empty array [].\n"
            "4. Confidence should reflect how strongly the source supports the claim (0.0â€“1.0).\n"
            "5. Keep evidence_excerpt short (1â€“2 sentences max).\n"
        )

    def _build_prompt(self, raw_text: str, operator: OperatorSpec) -> str:
        """Builds the user prompt for the LLM extraction call."""
        parts: List[str] = []

        # Context from operator
        parts.append(f"## Task\n{operator.description}\n")

        # Expected output structure
        tpl = operator.output_template
        parts.append(f"## Expected output entity: {tpl.root_class}")

        attrs = [f"  - {r.json_path} ({r.data_type})" for r in tpl.attributes]
        if attrs:
            parts.append("## Expected fields:\n" + "\n".join(attrs))

        # Output schema (if provided)
        if operator.output_schema:
            schema_str = json.dumps(operator.output_schema, indent=2)
            parts.append(f"## JSON Schema:\n```json\n{schema_str}\n```")

        # Required fields
        if tpl.required_fields:
            parts.append(
                "## Required fields (must not be null):\n"
                + "\n".join(f"  - {f}" for f in tpl.required_fields)
            )

        # Nested objects hint
        for key, nested in tpl.nested_objects.items():
            nested_attrs = [f"    - {r.json_path} ({r.data_type})" for r in nested.attributes]
            parts.append(f"## Nested object '{key}' ({nested.root_class}):\n" + "\n".join(nested_attrs))
            for nk, nn in nested.nested_objects.items():
                nn_attrs = [f"      - {r.json_path} ({r.data_type})" for r in nn.attributes]
                parts.append(f"  ## Nested '{nk}' ({nn.root_class}):\n" + "\n".join(nn_attrs))

        # Raw input (truncated)
        truncated = raw_text[:_MAX_INPUT_CHARS]
        if len(raw_text) > _MAX_INPUT_CHARS:
            truncated += f"\n\n[... truncated, {len(raw_text) - _MAX_INPUT_CHARS} chars omitted ...]"
        parts.append(f"## Raw input to extract from:\n{truncated}")

        return "\n\n".join(parts)
