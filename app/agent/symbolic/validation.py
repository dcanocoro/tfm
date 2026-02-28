"""
validation.py â€” Minimal Canonical Data Validation
===================================================
Pure utility functions for validating canonical JSON data against
``GraphTemplate`` requirements before lifting to RDF.

No external dependencies beyond the ontology models.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.agent.symbolic.knowledge_model import GraphTemplate

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_path(d: Any, path: str) -> Any:
    """Resolves a dot-notation path against a nested dict.

    Examples
    --------
    >>> get_path({"a": {"b": {"c": 42}}}, "a.b.c")
    42
    >>> get_path({"x": 1}, "x.y") is None
    True
    """
    parts = path.split(".")
    current = d
    for part in parts:
        if not isinstance(current, dict):
            return None
        current = current.get(part)
        if current is None:
            return None
    return current


# ---------------------------------------------------------------------------
# ValidationResult
# ---------------------------------------------------------------------------

@dataclass
class ValidationResult:
    """Outcome of ``validate_canonical``."""
    ok: bool = True
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Core validator
# ---------------------------------------------------------------------------

def validate_canonical(
    data: Any,
    template: GraphTemplate,
) -> ValidationResult:
    """Validates canonical data against a ``GraphTemplate``.

    Checks
    ------
    1. ``required_fields`` â€” each dot-path must be non-None in every item.
    2. ``min_confidence`` â€” if set and a ``confidence`` field exists, its value
       must be â‰¥ the threshold.

    Parameters
    ----------
    data : dict | list[dict]
        Canonical data produced by normalize/extract.
    template : GraphTemplate
        The template whose validation rules apply.

    Returns
    -------
    ValidationResult
        ``ok=True`` when all checks pass; otherwise ``ok=False`` with details.
    """
    result = ValidationResult()

    # Nothing to validate against?
    if not template.required_fields and template.min_confidence is None:
        return result

    items: List[Dict] = data if isinstance(data, list) else [data]

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            result.errors.append(f"Item {idx}: expected dict, got {type(item).__name__}")
            result.ok = False
            continue

        # --- required_fields ---
        for rfield in template.required_fields:
            val = get_path(item, rfield)
            if val is None or (isinstance(val, str) and val.strip() == ""):
                result.errors.append(f"Item {idx}: missing required field '{rfield}'")
                result.ok = False

        # --- min_confidence ---
        if template.min_confidence is not None:
            confidence = item.get("confidence")
            if confidence is not None:
                try:
                    conf_val = float(confidence)
                    if conf_val < template.min_confidence:
                        result.errors.append(
                            f"Item {idx}: confidence {conf_val:.2f} < threshold {template.min_confidence}"
                        )
                        result.ok = False
                except (ValueError, TypeError):
                    result.warnings.append(
                        f"Item {idx}: non-numeric confidence '{confidence}'"
                    )

    if not result.ok:
        logger.info(
            "Validation failed with %d error(s): %s",
            len(result.errors), "; ".join(result.errors[:5]),
        )

    return result
