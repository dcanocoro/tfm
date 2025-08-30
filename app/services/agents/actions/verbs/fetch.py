from __future__ import annotations
from typing import Any, Dict, List, Optional, Iterable
import time

from app.services.agents.agent_state import AgentState
from app.services.agents.actions.base_object import ObjectSpec
from app.services.agents.actions.base_verb import VerbSpec, register_verb
from app.utils.logging.logger import get_logger

logger = get_logger(__name__)

# --- Policy knobs (keep tiny & readable) ---
MAX_ROWS_DEFAULT = 10_000         # hard cap per call
ROW_WARN_THRESHOLD = 5_000        # emit warning if above
FETCH_TIMEOUT_S   = 25            # client should respect this

def _infer_type(value: Any) -> str:
    """Very small type inference for schema when source doesn't provide it."""
    if value is None: return "null"
    if isinstance(value, bool): return "boolean"
    if isinstance(value, int): return "integer"
    if isinstance(value, float): return "number"
    # naive timestamp detection omitted on purpose (keep simple)
    return "string"

def _infer_schema(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not records:
        return []
    first = records[0]
    schema = []
    for k, v in first.items():
        schema.append({"name": k, "type": _infer_type(v), "nullable": True})
    return schema

def _normalize_envelope(
    *,
    object_name: str,
    source: str,
    query_sig: str,
    records: List[Dict[str, Any]],
    schema: Optional[List[Dict[str, Any]]] = None,
    cursor: Optional[str] = None,
    started_at: float,
    warnings: Optional[List[str]] = None,
) -> Dict[str, Any]:
    ended_at = time.time()
    schema = schema or _infer_schema(records)
    return {
        "schema": schema,
        "records": records,
        "stats": {
            "row_count": len(records),
            "latency_s": round(ended_at - started_at, 3),
        },
        "provenance": {
            "source": source,
            "query_sig": query_sig,      # sanitized signature / hash (object provides in spec)
            "fetched_at": ended_at,
            "object": object_name,
        },
        "cursor": cursor,               # for pagination
        "warnings": warnings or [],
    }

class FetchVerb(VerbSpec):
    """
    Fetch = connect to an external source, run a query built from the object’s fetch_spec,
    and store a normalized envelope in working memory at:
        volatile.working_memory.fetch.<object_name>
    """

    name = "fetch"
    capability_tags = ["retrieval"]
    risk_tier = "low"

    # --- Contract: an object is "fetchable" if it provides fetch_spec(state, args) -> Dict ---
    def supports(self, obj: ObjectSpec) -> bool:
        return hasattr(obj, "fetch_spec") and callable(getattr(obj, "fetch_spec"))

    def preconditions(self, obj: ObjectSpec, args: Dict[str, Any]) -> List[str]:
        # Keep it permissive; objects can encode stricter checks inside fetch_spec if they want.
        return []

    def execute(self, obj: ObjectSpec, state: AgentState, args: Dict[str, Any], tools: Dict[str, Any]) -> Dict[str, Any]:
        # 1) Ask the object what to fetch (source + selectors + safe signature)
        spec = obj.fetch_spec(state, args)  # required keys: source, query, query_sig
        try:
            source_name: str = spec["source"]
            query: Dict[str, Any] = spec["query"]
            query_sig: str = spec.get("query_sig", f"{obj.name()}:{source_name}")
            limit: int = int(spec.get("limit", MAX_ROWS_DEFAULT))
        except Exception as e:
            raise RuntimeError(f"[fetch] invalid fetch_spec for object '{obj.name()}': {e}")

        # 2) Resolve a data source client from a lightweight registry
        #    Expect a module: app.services.agents.actions.data_sources with get_client(name) -> client
        try:
            from app.services.agents.actions import data_sources  # tiny registry you control
            client = data_sources.get_client(source_name)
        except Exception as e:
            raise RuntimeError(f"[fetch] no data source client for '{source_name}': {e}")

        # Client contract (keep simple):
            #   client.query(query: Dict[str, Any], *, timeout_s: int, limit: int)
            #   -> Dict with keys: records: Iterable[Dict], schema?: List[Dict], cursor?: str
        started = time.time()
        try:
            raw = client.query(query, timeout_s=FETCH_TIMEOUT_S, limit=min(limit, MAX_ROWS_DEFAULT))
        except Exception as e:
            raise RuntimeError(f"[fetch] query failed for source '{source_name}': {e}")

        # 3) Normalize output into the standard envelope
        recs_iter: Iterable[Dict[str, Any]] = raw.get("records", [])
        records: List[Dict[str, Any]] = list(recs_iter)
        cursor: Optional[str] = raw.get("cursor")
        schema: Optional[List[Dict[str, Any]]] = raw.get("schema")

        warns: List[str] = []
        if len(records) >= ROW_WARN_THRESHOLD:
            warns.append(f"large_result: {len(records)} rows")
        if len(records) >= MAX_ROWS_DEFAULT:
            warns.append(f"truncated_at_cap: {MAX_ROWS_DEFAULT}")

        envelope = _normalize_envelope(
            object_name=obj.name(),
            source=source_name,
            query_sig=query_sig,
            records=records,
            schema=schema,
            cursor=cursor,
            started_at=started,
            warnings=warns,
        )

        # 4) Persist to working memory under a stable, object-specific key
        wm = state.setdefault("volatile", {}).setdefault("working_memory", {})
        wm_fetch = wm.setdefault("fetch", {})
        wm_fetch[obj.name()] = envelope

        # 5) Return a compact execution payload (for ledger step results)
        payload = {
            "type": "step",
            "verb": "fetch",
            "object": obj.name(),
            "row_count": envelope["stats"]["row_count"],
            "cursor": bool(cursor),
            "warnings": warns,
        }
        logger.info("fetch_completed",
                    object=obj.name(),
                    source=source_name,
                    rows=payload["row_count"],
                    cursor=payload["cursor"])
        return payload

# Register the verb
register_verb(FetchVerb())
