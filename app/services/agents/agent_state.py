# app/services/agents/agent_state.py
from __future__ import annotations
from typing import Any, Dict, List
import time
import threading
import json
from uuid import uuid4
from copy import deepcopy

__all__ = [
    "AgentState", "AgentStateStore", "GLOBAL_STATE_STORE"
]

MAX_EVENTS = 200
MAX_RUNS = 50         # new: trim old runs
MAX_STEPS_PER_RUN = 200

def _deep_merge(dst: Dict[str, Any], src: Dict[str, Any]) -> None:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = v

def _changed_paths(d: Dict[str, Any], prefix: str = "") -> List[str]:
    paths = []
    for k, v in d.items():
        p = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict) and v:
            inner = _changed_paths(v, p)
            paths.extend(inner if inner else [p])  # include parent if empty dict
        else:
            paths.append(p)
    return paths


class AgentState(dict):
    def __init__(self, **kw):
        super().__init__()
        now = time.time()

        # Id
        self["id"] = kw.get("id") or kw.get("session_id") or "agent:default"
        self["rev"] = int(kw.get("rev", 0))
        self["owner"] = kw.get("owner", {"user_id": None})
        self["created_at"] = kw.get("created_at", now)
        self["updated_at"] = kw.get("updated_at", now)

        # User owned attributes
        self["inputs"] = kw.get("inputs", {
            "conversation": kw.get("conversation", []),
            "goal": {"name": None, "params": {}},
            "slots": kw.get("slots", {}),
            "preferences": kw.get("user", {}).get("preferences", {}),  # migrate risk_profile here if present
            "constraints": {},
        })

        # System owned attributes
        self["derived"] = kw.get("derived", {
            "intent": {"name": kw.get("intent"), "confidence": None, "strategy": None, "at": None},
            "goal_status": {"reached": False, "need_confirmation": True, "reasoning": "", "strategy": "heuristic", "at": None},
            "answer": {"text": kw.get("last_answer"), "at": None, "based_on_rev": None},
            "subworkflow": kw.get("subworkflow_progress", {}),
        })

        # Observability
        self["ledger"] = kw.get("ledger", {
            "events": [],
            "runs": [],
            "budgets": { "day_tokens": {"limit": None, "used": 0}, "run_tokens": {"limit": None, "used": 0} }
        })
        self["provenance"] = kw.get("provenance", { "answer": {"inputs_rev": None, "stale": False, "upstream_hash": None} })

        # Volatile state
        self["volatile"] = kw.get("volatile", { "working_memory": kw.get("working_memory", {}), "caches": {} })


    def snapshot(self, include_volatile: bool = False) -> Dict[str, Any]:
        """
        Return a safe, JSON-serializable copy of the state.

        - By default excludes volatile data (e.g., working_memory, caches)
          to avoid heavy or transient fields in persisted views.
        - If `include_volatile=True`, includes them as well.

        Typical usage:
            • Endpoint → to send state back in a `ChatResponse`.
            • Persistence layer → to store durable agent state on disk/DB.
        """
        data = {k: v for k, v in self.items() if k not in ("volatile",)}
        if include_volatile:
            data["volatile"] = self.get("volatile", {})
        return json.loads(json.dumps(data))  # deep copy via JSON

    # --- ownership-safe mutations ---
    def update_inputs(self, changes: Dict[str, Any], actor: str = "user", note: str = "") -> None:
        """
        Apply user or background edits into `inputs.*` safely.

        - Deep-merges `changes` into the `inputs` section.
        - Increments `rev` (revision number) to mark a material change.
        - Updates timestamps and records an `events` entry.
        - Marks dependent artifacts (like `answer`) as stale.

        Typical usage:
            • Endpoint → when a user sends a new message or edits goal/slots.
            • Background jobs → to refresh slots or cached inputs.
        """
        _deep_merge(dst=self["inputs"], src=changes)
        self["rev"] += 1
        self["updated_at"] = time.time()
        self._record_event("user_edit" if actor == "user" else "background_update",
                           paths=_changed_paths(changes, prefix="inputs"),
                           note=note, actor=actor)
        self._mark_stale(keys=["answer"])

    def set_intent(self, name: str, confidence: float, strategy: str) -> None:
        """
        Store system-derived intent under `derived.intent`.

        - Saves intent name, confidence, strategy, and timestamp.
        - Records an `intent_update` event for traceability.

        Typical usage:
            • IntentDetector → after LLM/rule-based detection of intent.
        """
        self["derived"]["intent"] = {
            "name": name, "confidence": confidence, "strategy": strategy, "at": time.time()
        }
        self._record_event("intent_update", paths=["derived.intent"], note=strategy, actor="system")

    def set_answer(self, text: str) -> None:
        """
        Save the final answer artifact.

        - Writes answer text to `derived.answer` with timestamp
          and revision (`based_on_rev`).
        - Updates provenance to show freshness against `rev`.
        - Records an `artifact_update` event.

        Typical usage:
            • Terminal action (`generate.answer`) → after producing a user-facing answer.
        """
        now = time.time()
        self["derived"]["answer"] = {"text": text, "at": now, "based_on_rev": self["rev"]}
        self["provenance"]["answer"] = {"inputs_rev": self["rev"], "stale": False, "upstream_hash": None}
        self["updated_at"] = now
        self._record_event("artifact_update", paths=["derived.answer"], note="generate.answer", actor="system")

    def set_goal_status(self, reached: bool, need_confirmation: bool, reasoning: str, strategy: str) -> None:
        """
        Record the latest goal-evaluation status.

        - Stores whether the goal was reached, if confirmation is needed,
          reasoning, strategy, and timestamp.

        Typical usage:
            • GoalEvaluator → after heuristic/LLM-based evaluation.
        """
        self["derived"]["goal_status"] = {
            "reached": reached, "need_confirmation": need_confirmation,
            "reasoning": reasoning, "strategy": strategy, "at": time.time()
        }

    # --- freshness / provenance ---
    def is_stale(self, key: str = "answer") -> bool:
        """
        Check whether a derived artifact is stale relative to inputs.

        - Compares the artifact’s recorded `inputs_rev` against current `rev`.
        - Returns True if the artifact is outdated.

        Typical usage:
            • Scheduler → to decide if a refresh run (MINOR profile) is needed.
            • UI → to display “out of date” badges on last answer.
        """
        p = self["provenance"].get(key) or {}
        return bool(p.get("inputs_rev") is not None and p.get("inputs_rev") != self["rev"])

    def _mark_stale(self, keys: List[str]) -> None:
        """
        Internal helper: mark specific derived artifacts as stale.

        Typical usage:
            • Called automatically after `update_inputs`.
        """
        for k in keys:
            self["provenance"].setdefault(k, {})
            self["provenance"][k]["stale"] = True

    # --- run ledger ---
    def begin_run(self, profile: str, reason: str, budget: Dict[str, int]) -> str:
        """
        Start a bounded execution run.

        - Appends a run entry under `ledger.runs` with metadata, budget, and start time.
        - Records a `run_start` event.
        - Returns a generated `run_id`.

        Typical usage:
            • Scheduler → before invoking the Controller’s plan–act–evaluate loop.
        """
        run_id = f"run-{int(time.time()*1000)}"
        self["ledger"].setdefault("runs", []).append({
            "id": run_id, "profile": profile, "reason": reason,
            "started_at": time.time(), "ended_at": None, "steps": [], "budget": budget
        })
        self._record_event("run_start", paths=[], note=f"{profile}:{reason}", actor="system")
        return run_id

    def append_step(self, name: str, args: Dict[str, Any], result: Dict[str, Any]) -> None:
        """
        Append an executed step to the current run.

        - Records step name, arguments, result, and timestamp
          in the latest run’s `steps` list.

        Typical usage:
            • ExecutionEngine → after executing an action inside a run.
        """
        run = self["ledger"]["runs"][-1]
        run["steps"].append({"name": name, "args": args, "result": result, "at": time.time()})

    def end_run(self) -> None:
        """
        Mark the current run as ended.

        - Sets `ended_at` on the latest run.
        - Records a `run_end` event.

        Typical usage:
            • Controller → after completing or aborting a bounded run.
        """
        run = self["ledger"]["runs"][-1]
        run["ended_at"] = time.time()
        self._record_event("run_end", paths=[], note="", actor="system")

    # --- events ---
    def _record_event(self, typ: str, paths: List[str], note: str, actor: str) -> None:
        """
        Internal helper: append a compact event entry to `ledger.events`.

        - Stores type, changed paths, actor, timestamp, and a note.
        - Keeps the list trimmed (max 200 entries) to prevent unbounded growth.

        Typical usage:
            • Called by mutation methods (`update_inputs`, `set_intent`, `begin_run`, etc.)
              to track why/when changes occurred.
        """
        evts = self["ledger"].setdefault("events", [])
        evts.append({
            "id": f"evt-{int(time.time()*1000)}", "type": typ, "paths": paths,
            "at": time.time(), "actor": actor, "note": note
        })
        if len(evts) > 200:  # trim
            del evts[: len(evts) - 200]


class AgentStateStore:
    """Store concurrente in‑memory + interfaz de persistencia.
    Para producción: reemplazar con Redis / tabla agent_sessions.
    """
    def __init__(self):
        self._lock = threading.RLock()
        self._states: Dict[str, AgentState] = {}

    def get_or_create(self, key: str) -> AgentState:
        with self._lock:
            if key not in self._states:
                self._states[key] = AgentState(session_id=key)
            return self._states[key]

    def set(self, key: str, state: AgentState):
        with self._lock:
            self._states[key] = state

    def serialize_all(self) -> Dict[str, Any]:  # util debug
        with self._lock:
            return {k: s.snapshot() for k, s in self._states.items()}


# Instancia global. En multi‑proceso usar almacenamiento externo.
GLOBAL_STATE_STORE = AgentStateStore()