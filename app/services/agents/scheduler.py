# app/services/agents/scheduler.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, Deque, Optional, Callable, List
from collections import deque
import threading
import time

from app.services.agents.agent_state import AgentState
from app.services.agents.agent_controller import AgentController
from app.services.agents.plan.policy import PolicyGate
from app.services.agents.plan.planner import Planner
from app.services.agents.actions.execution_engine import ExecutionEngine

# ---------- Events ----------

@dataclass(frozen=True)
class Event:
    """Boundary-born cause of change; fed into the Scheduler."""
    type: str  # "run_pressed" | "user_edit" | "background_update" | "data_update" | "timer_tick"
    session_id: str
    at: float
    actor: str = "system"
    paths: List[str] = field(default_factory=list)   # dotted paths touched / relevant
    note: str = ""
    priority: int = 0                                # larger = more important

# ---------- Profiles ----------

@dataclass(frozen=True)
class RunProfile:
    """Profiles determine how long the agent will run for"""
    name: str                  # "MINOR" | "MAJOR"
    max_steps: int
    auto_accept_completion: bool

MINOR = RunProfile("MINOR", max_steps=1, auto_accept_completion=True)
MAJOR = RunProfile("MAJOR", max_steps=3, auto_accept_completion=False)

# ---------- Scheduler ----------

class Scheduler:
    """
    Owns: event queue, trigger policy, preflight checks, budgets, and background jobs.
    Decides WHEN/HOW BIG; never WHAT (Planner/Controller handle that).
    """

    def __init__(
        self,
        *,
        planner: Planner,
        executor: ExecutionEngine,
        goal_evaluator=None,              # optional: pass-through to controller
        debounce_ms: Dict[str, int] | None = None,
        min_gap_between_runs_s: float = 1.0,
        day_run_cap: Optional[int] = None,
    ):
        self._planner = planner
        self._executor = executor
        self._goal_evaluator = goal_evaluator
        self._q: Deque[Event] = deque()
        self._lock = threading.RLock()
        self._last_event_at: Dict[str, float] = {}
        self._last_run_at: float = 0.0
        self._last_inputs_rev_run: Optional[int] = None
        self._debounce_ms = debounce_ms or {
            "user_edit": 150,          # coalesce rapid typing
            "background_update": 200,  # coalesce bursty feeds
            "data_update": 200,
            "timer_tick": 500,
            "run_pressed": 0,          # never debounce a button press
        }
        self._min_gap_between_runs_s = min_gap_between_runs_s
        self._day_run_cap = day_run_cap

        # Background jobs: name -> (interval_s, last_at, fn -> Dict[str,Any] or None)
        self._bg_jobs: Dict[str, tuple[float, float, Callable[[AgentState], Optional[Dict[str, Any]]]]] = {}

    # ---------- Public API ----------

    def on_event(self, event: Event, state: AgentState) -> Optional[Dict[str, Any]]:
        """Push event → maybe run → return run metadata if a run occurred."""
        with self._lock:
            if not self._admit_event(event):
                return None
            self._q.append(event)
            return self._drain(state)

    def register_background_job(
        self,
        name: str,
        interval_s: float,
        fn: Callable[[AgentState], Optional[Dict[str, Any]]],
        now: Optional[float] = None,
    ) -> None:
        """Register a timed job. When due, it runs fn(state) and emits a data_update event if fn returns data."""
        self._bg_jobs[name] = (interval_s, (now or time.time()), fn)

    def run_background_jobs_due(self, state: AgentState, now: Optional[float] = None) -> List[Event]:
        """Poll due jobs and enqueue data_update events. Caller can invoke this from a FastAPI task or cron."""
        now = now or time.time()
        emitted: List[Event] = []
        with self._lock:
            for name, (interval, last_at, fn) in list(self._bg_jobs.items()):
                if now - last_at >= interval:
                    # execute job outside of event/run path; keep it cheap
                    try:
                        changes = fn(state)  # may write into inputs.* using state.update_inputs(...)
                    except Exception as e:
                        changes = None
                    # refresh the last-at
                    self._bg_jobs[name] = (interval, now, fn)
                    # always emit a data_update; the Trigger Policy decides whether to run
                    evt = Event(
                        type="data_update",
                        session_id=state["id"],
                        at=now,
                        actor="job:"+name,
                        paths=list(changes.keys()) if isinstance(changes, dict) else [],
                        note="background job completed",
                        priority=0,
                    )
                    self._q.append(evt)
                    emitted.append(evt)
        return emitted

    # ---------- Internals ----------

    def _admit_event(self, evt: Event) -> bool:
        # basic per-type debounce
        last = self._last_event_at.get(evt.type, 0.0)
        if (evt.at - last) * 1000.0 < self._debounce_ms.get(evt.type, 0):
            return False
        self._last_event_at[evt.type] = evt.at
        return True

    def _preflight(self, evt: Event, state: AgentState) -> tuple[bool, str]:
        """
        Cheap checks to avoid waste. Returns (ok_to_run, reason_or_block).
        Keep this O(1) and no-LLM.
        """
        # Hard cap on daily runs (optional)
        if self._day_run_cap is not None:
            runs_today = _count_runs_today(state)
            if runs_today >= self._day_run_cap:
                return False, "day_run_cap_reached"

        # Respect a minimum inter-run gap unless user pressed run
        if evt.type != "run_pressed":
            if time.time() - self._last_run_at < self._min_gap_between_runs_s:
                return False, "recent_run_gap"

        # If nothing changed since last answer and this isn't a button press: skip
        stale = False
        try:
            stale = state.is_stale("answer")
        except Exception:
            # fallback for legacy states: compare rev with any recorded rev in answer
            ans = (state.get("derived", {}).get("answer") or state.get("last_answer") or "").strip()
            stale = bool(ans)  # if we had an answer, treat user edits as potentially needing refresh
        if not stale and evt.type != "run_pressed":
            # If we have no answer at all, we should allow a run (MINOR) to produce one
            have_answer = bool((state.get("derived", {}).get("answer", {}) or {}).get("text") or state.get("last_answer"))
            if have_answer:
                return False, "no_material_change"

        # Cheap input presence check for MAJOR runs (slots/goal completeness)
        # Don't block MINOR refreshes; the profile selector will downgrade.
        return True, "ok"

    def _select_profile(self, evt: Event, state: AgentState) -> tuple[Optional[RunProfile], str]:
        """
        Decide how big the run should be. Return (profile, why_now).
        Rules are conservative and readable; tune as you learn.
        """
        # 1) Button press: respect user's intent, prefer MAJOR if inputs look complete, else MINOR.
        if evt.type == "run_pressed":
            if _slots_complete(state):
                return MAJOR, "user_requested_and_inputs_complete"
            return MINOR, "user_requested_but_inputs_incomplete"

        # 2) User edits: if goal/slots changed materially -> maybe MAJOR; else conversations -> MINOR.
        if evt.type == "user_edit":
            if _touched(evt, ["inputs.goal", "inputs.slots"]) and _slots_complete(state):
                return MAJOR, "material_goal_or_slots_change"
            return MINOR, "light_user_edit"

        # 3) Background/data updates: only escalate if answer is stale and relevant paths changed.
        if evt.type in ("background_update", "data_update"):
            if _answer_stale(state) and _touched(evt, ["inputs.", "volatile.caches", "derived.intent"]):
                return MINOR, "refresh_due_to_upstream_change"
            return None, "update_not_material"

        # 4) Timer ticks: background upkeep only (no run).
        if evt.type == "timer_tick":
            return None, "timer_noop"

        # Default safety
        return MINOR, "default_minor"

    def _drain(self, state: AgentState) -> Optional[Dict[str, Any]]:
        """
        Drain one event (coalesced policy). Keep it single-event to remain predictable.
        """
        if not self._q:
            return None
        evt = self._pick_highest_priority()
        ok, why = self._preflight(evt, state)
        if not ok:
            return {"started": False, "event": evt.type, "why_not": why}

        profile, why_now = self._select_profile(evt, state)
        if not profile:
            return {"started": False, "event": evt.type, "why_not": "no_profile_selected", "explanation": why_now}

        # Budget: read simple caps from state; keep it permissive if unset
        budget = {
            "steps": profile.max_steps,
            "tokens_cap": _get_budget_cap(state, "run_tokens"),  # may be None
        }

        # Start run
        run_id = state.begin_run(profile=profile.name, reason=f"{evt.type}:{why_now}", budget=budget)
        controller = AgentController(
            planner=self._planner,
            executor=self._executor,
            goal_evaluator=self._goal_evaluator,
            max_steps=profile.max_steps,
            auto_accept_completion=profile.auto_accept_completion,
        )

        started_at = time.time()
        try:
            final_state = controller.run(state)
            status = "completed"
        except Exception as e:
            status = f"error:{type(e).__name__}"
            raise
        finally:
            state.end_run()
            self._last_run_at = time.time()
            self._last_inputs_rev_run = state.get("rev")

        return {
            "started": True,
            "event": evt.type,
            "profile": profile.name,
            "why_now": why_now,
            "status": status,
            "latency_s": round(time.time() - started_at, 3),
            "run_id": run_id,
        }

    def _pick_highest_priority(self) -> Event:
        # Simple linear scan (queue is small in single-user scenario)
        best_idx = 0
        best_pri = -10**9
        for i, e in enumerate(self._q):
            if e.priority > best_pri:
                best_idx, best_pri = i, e.priority
        evt = self._q[best_idx]
        del self._q[best_idx]
        return evt

# ---------- tiny helpers ----------

def _count_runs_today(state: AgentState) -> int:
    runs = (state.get("ledger", {}) or {}).get("runs", []) or []
    # naive "today" by 24h window; replace with tz-aware if needed
    cutoff = time.time() - 86400
    return sum(1 for r in runs if (r.get("started_at") or 0) >= cutoff)

def _get_budget_cap(state: AgentState, key: str) -> Optional[int]:
    try:
        return (state["ledger"]["budgets"][key] or {}).get("limit")
    except Exception:
        return None

def _touched(evt: Event, prefixes: List[str]) -> bool:
    if not evt.paths:
        return False
    return any(any(p.startswith(pref) for pref in prefixes) for p in evt.paths)

def _slots_complete(state: AgentState) -> bool:
    # Prefer new structure
    slots = (
        state.get("inputs", {}).get("slots")
        if "inputs" in state else state.get("slots", {})
    ) or {}
    # minimal heuristic: any non-empty slots is "complete enough" for MAJOR
    if isinstance(slots, dict) and any(bool(v) for v in slots.values()):
        return True
    return False

def _answer_stale(state: AgentState) -> bool:
    try:
        return state.is_stale("answer")
    except Exception:
        return False
