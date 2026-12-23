from __future__ import annotations

from typing import Any

from app.state import get_state

INACTIVE_STATUSES = {"cancelled", "completed", "rejected", "declined"}


def task_schedule_warnings(
    task: dict[str, Any], *, snapshot: dict[str, Any] | None = None
) -> list[dict[str, str]]:
    if task.get("status") in INACTIVE_STATUSES:
        return []
    start = task.get("start_date") or task.get("due_date")
    end = task.get("due_date") or task.get("start_date")
    if not start or not end:
        return []

    if snapshot is None:
        state = get_state()
        with state.lock:
            snapshot = {
                "tasks": {key: dict(record) for key, record in state.tasks.items()},
                "calendar_events": {key: dict(record) for key, record in state.calendar_events.items()},
                "meetings": {key: dict(record) for key, record in state.meetings.items()},
                "planner_entries": {key: dict(record) for key, record in state.planner_entries.items()},
            }
    records = [
        ("task", record)
        for record_id, record in snapshot["tasks"].items()
        if record_id != task.get("id")
    ]
    records += [("event", record) for record in snapshot["calendar_events"].values()]
    records += [("meeting", record) for record in snapshot["meetings"].values()]
    records += [
        ("planner", record)
        for record in snapshot["planner_entries"].values()
        if not task.get("id") or record.get("task_id") != task["id"]
    ]

    warnings = []
    for kind, other in records:
        if other.get("status") in INACTIVE_STATUSES:
            continue
        if kind == "task":
            other_start = other.get("start_date") or other.get("due_date")
            other_end = other.get("due_date") or other.get("start_date")
        else:
            other_start = other.get("date") or other.get("scheduled_date")
            other_end = other.get("end_date") or other_start
        if not other_start or not other_end or start > other_end or other_start > end:
            continue
        if task.get("start_time") and other.get("start_time") and other.get("end_time"):
            if task["start_time"] >= other["end_time"] or other["start_time"] >= task["end_time"]:
                continue
        warnings.append({
            "type": kind,
            "title": str(other.get("title") or ""),
            "start_date": max(start, other_start),
            "end_date": min(end, other_end),
            "start_time": str(other.get("start_time") or ""),
            "end_time": str(other.get("end_time") or ""),
        })
    return sorted(warnings, key=lambda item: (
        item["start_date"], item["start_time"], item["type"], item["title"].casefold()
    ))
