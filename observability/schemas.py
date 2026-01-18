from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class DerivedEvent:
    session_id: str
    event_idx: int
    phase: str

    tool_name: Optional[str] = None
    tool_args: Optional[Dict[str, Any]] = None

    result_text: Optional[str] = None
    result_kind: Optional[str] = None

    is_error: bool = False
    error_type: Optional[str] = None

    rationale: Optional[str] = None

    meta: Dict[str, Any] = field(default_factory=dict)
