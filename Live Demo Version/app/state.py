from __future__ import annotations

from dataclasses import dataclass, field
from threading import RLock
from typing import Any

from flask import current_app, has_request_context, session

Record = dict[str, Any]


@dataclass
class ApplicationState:
    """Temporary records shared by this Flask application's modules."""

    profile: Record = field(default_factory=dict)
    settings: Record = field(default_factory=dict)
    tasks: dict[str, Record] = field(default_factory=dict)
    planner_entries: dict[str, Record] = field(default_factory=dict)
    planner_proposals: dict[str, Record] = field(default_factory=dict)
    calendar_events: dict[str, Record] = field(default_factory=dict)
    leave_records: dict[str, Record] = field(default_factory=dict)
    public_holidays: dict[str, Record] = field(default_factory=dict)
    meetings: dict[str, Record] = field(default_factory=dict)
    operational_activities: dict[str, Record] = field(default_factory=dict)
    documents: dict[str, Record] = field(default_factory=dict)
    productivity_goals: dict[str, Record] = field(default_factory=dict)
    demo_mode: str = "ai_enabled"
    ai_request_timestamps: dict[str, list[float]] = field(default_factory=dict, repr=False)
    lock: RLock = field(default_factory=RLock, repr=False, compare=False)


def get_state() -> ApplicationState:
    """Return the shared in-memory state for the active Flask application."""
    if has_request_context() and session.get("username"):
        account = current_app.extensions["accounts"].get(session["username"])
        if account is not None:
            return account["state"]
    state = current_app.extensions.get("application_state")
    if not isinstance(state, ApplicationState):
        raise RuntimeError("Application state has not been initialized.")
    return state
