from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, time, timezone
from typing import Any
from uuid import uuid4

from app.services.calendar_service import holiday_period, holidays_for_profile
from app.services.groq_service import PlannerAIResponse, propose_task_order
from app.services.task_conflict_service import task_schedule_warnings
from app.services.time_away_service import time_away_warnings
from app.state import ApplicationState, get_state

WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
ACTIVE_STATUSES = {"not_started", "in_progress", "on_hold"}
INACTIVE_EVENT_STATUSES = {"cancelled", "completed", "rejected", "declined"}
MAX_FOCUS_BLOCK_MINUTES = 180
BREAK_AFTER_MINUTES = 120
BREAK_DURATION_MINUTES = 15
MEETING_BUFFER_MINUTES = 15


class PlanningError(Exception):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _minute(value: time) -> int:
    return value.hour * 60 + value.minute


def _time_from_minute(value: int) -> str:
    return f"{value // 60:02d}:{value % 60:02d}"


def _parse_time(value: object, record_name: str) -> time:
    try:
        return time.fromisoformat(str(value))
    except ValueError as error:
        raise PlanningError(
            "availability_data_invalid",
            f"A recorded {record_name} has an invalid time and must be corrected before planning.",
            409,
        ) from error


def _parse_date(value: object, record_name: str) -> date:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as error:
        raise PlanningError(
            "availability_data_invalid",
            f"A recorded {record_name} has an invalid date and must be corrected before planning.",
            409,
        ) from error


def _active_record(record: dict[str, Any]) -> bool:
    return str(record.get("status", "")).casefold() not in INACTIVE_EVENT_STATUSES


def _state_snapshot(state: ApplicationState) -> dict[str, Any]:
    with state.lock:
        return {
            "profile": dict(state.profile),
            "settings": dict(state.settings),
            "tasks": {key: dict(value) for key, value in state.tasks.items()},
            "planner_entries": {
                key: dict(value) for key, value in state.planner_entries.items()
            },
            "meetings": {key: dict(value) for key, value in state.meetings.items()},
            "calendar_events": {
                key: dict(value) for key, value in state.calendar_events.items()
            },
            "leave_records": {
                key: dict(value) for key, value in state.leave_records.items()
            },
            "public_holidays": {
                key: dict(value) for key, value in state.public_holidays.items()
            },
            "operational_activities": {
                key: dict(value)
                for key, value in state.operational_activities.items()
            },
            "planner_proposals": {
                key: deepcopy(value) for key, value in state.planner_proposals.items()
            },
        }


def _day_constraints(
    snapshot: dict[str, Any],
    target_date: date,
    ignored_entry_ids: set[str] | None = None,
) -> dict[str, Any]:
    profile = snapshot["profile"]
    work_start_value = profile.get("work_start", "")
    work_end_value = profile.get("work_end", "")
    working_days = profile.get("working_days", [])
    if not work_start_value or not work_end_value or not working_days:
        raise PlanningError(
            "working_hours_required",
            "Set your working hours and at least one working day in Settings before planning.",
        )
    start = _minute(_parse_time(work_start_value, "profile working hours"))
    end = _minute(_parse_time(work_end_value, "profile working hours"))
    if start >= end:
        raise PlanningError(
            "working_hours_invalid",
            "Your configured working hours need to be corrected before planning.",
        )

    matching_holidays = holidays_for_profile(
        list(snapshot["public_holidays"].values()),
        profile,
    )
    for holiday in matching_holidays:
        if not _active_record(holiday):
            continue
        holiday_start, holiday_end = holiday_period(holiday)
        if holiday_start <= target_date <= holiday_end:
            raise PlanningError(
                "public_holiday",
                "The selected date is a recorded public holiday. Choose another working day.",
            )

    for leave in snapshot["leave_records"].values():
        if not _active_record(leave):
            continue
        leave_start = _parse_date(leave.get("start_date"), "leave record")
        leave_end = _parse_date(leave.get("end_date") or leave.get("start_date"), "leave record")
        if leave_end < leave_start:
            raise PlanningError(
                "availability_data_invalid",
                "A recorded leave period has its end date before its start date.",
                409,
            )
        if leave_start <= target_date <= leave_end:
            raise PlanningError(
                "recorded_leave",
                "The selected date falls during recorded leave. Choose another working day.",
            )

    if WEEKDAYS[target_date.weekday()] not in working_days:
        raise PlanningError(
            "non_working_day",
            "The selected date is not one of your configured working days.",
        )

    busy: list[dict[str, Any]] = []
    ignored_entry_ids = ignored_entry_ids or set()

    def add_interval(
        record: dict[str, Any],
        record_name: str,
        default_buffer: int = 0,
    ) -> None:
        start_value = record.get("start_time")
        end_value = record.get("end_time")
        if not start_value and not end_value:
            busy.append(
                {
                    "start": 0,
                    "end": 1440,
                    "title": str(record.get("title") or record_name),
                    "source": record_name,
                }
            )
            return
        if not start_value or not end_value:
            raise PlanningError(
                "availability_data_invalid",
                f"A recorded {record_name} is missing a start or end time.",
                409,
            )
        interval_start = _minute(_parse_time(start_value, record_name))
        interval_end = _minute(_parse_time(end_value, record_name))
        if interval_start >= interval_end:
            raise PlanningError(
                "availability_data_invalid",
                f"A recorded {record_name} has an end time that is not after its start time.",
                409,
            )
        busy.append(
            {
                "start": max(0, interval_start - default_buffer),
                "end": min(1440, interval_end + default_buffer),
                "title": str(record.get("title") or record_name),
                "source": record_name,
            }
        )

    for meeting in snapshot["meetings"].values():
        if not _active_record(meeting):
            continue
        if _parse_date(meeting.get("date"), "meeting") == target_date:
            add_interval(meeting, "meeting", MEETING_BUFFER_MINUTES)

    for event in snapshot["calendar_events"].values():
        if not _active_record(event):
            continue
        event_start = _parse_date(event.get("date"), "calendar event")
        event_end = _parse_date(
            event.get("end_date") or event.get("date"),
            "calendar event",
        )
        if event_end < event_start:
            raise PlanningError(
                "availability_data_invalid",
                "A recorded calendar event has an end date before its start date.",
                409,
            )
        if event_start <= target_date <= event_end:
            add_interval(event, "calendar event", 10)

    for task in snapshot["tasks"].values():
        if task.get("status") not in ACTIVE_STATUSES:
            continue
        if task.get("start_time") and task.get("end_time"):
            task_date = task.get("start_date") or task.get("due_date")
            if task_date and _parse_date(task_date, "task") == target_date:
                add_interval(task, "timed task")

    for entry_id, entry in snapshot["planner_entries"].items():
        if entry_id in ignored_entry_ids or not _active_record(entry):
            continue
        if _parse_date(entry.get("date"), "planner entry") == target_date:
            add_interval(entry, "existing scheduled work")

    merged_busy: list[dict[str, Any]] = []
    for interval in sorted(busy, key=lambda item: (item["start"], item["end"])):
        if merged_busy and interval["start"] <= merged_busy[-1]["end"]:
            merged_busy[-1]["end"] = max(merged_busy[-1]["end"], interval["end"])
            merged_busy[-1]["title"] = (
                f"{merged_busy[-1]['title']}, {interval['title']}"
            )
        else:
            merged_busy.append(interval.copy())

    available: list[dict[str, int]] = []
    cursor = start
    for interval in merged_busy:
        interval_start = max(start, interval["start"])
        interval_end = min(end, interval["end"])
        if interval_start > cursor:
            available.append({"start": cursor, "end": interval_start})
        cursor = max(cursor, interval_end)
    if cursor < end:
        available.append({"start": cursor, "end": end})

    return {
        "work_start": start,
        "work_end": end,
        "busy_intervals": merged_busy,
        "individual_busy_intervals": busy,
        "available_intervals": available,
        "available_minutes": sum(item["end"] - item["start"] for item in available),
    }


def get_planner_overview(start_date: date, end_date: date) -> dict[str, Any]:
    snapshot = _state_snapshot(get_state())
    entries = [
        entry
        for entry in snapshot["planner_entries"].values()
        if start_date <= _parse_date(entry.get("date"), "planner entry") <= end_date
    ]
    entries.sort(key=lambda entry: (entry["date"], entry["start_time"]))
    proposals = [
        proposal
        for proposal in snapshot["planner_proposals"].values()
        if _parse_date(proposal.get("target_date"), "planner proposal") <= end_date
        and _parse_date(proposal.get("end_date") or proposal.get("target_date"), "planner proposal") >= start_date
    ]
    proposals.sort(key=lambda proposal: proposal["created_at"], reverse=True)
    profile = snapshot["profile"]
    return {
        "entries": entries,
        "task_conflicts": _planner_task_conflicts(snapshot, start_date, end_date),
        "proposal": proposals[0] if proposals else None,
        "availability": {
            "working_days": profile.get("working_days", []),
            "work_start": profile.get("work_start", ""),
            "work_end": profile.get("work_end", ""),
            "timezone": profile.get("timezone", ""),
            "can_plan": bool(
                profile.get("working_days")
                and profile.get("work_start")
                and profile.get("work_end")
            ),
        },
        "range": {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
    }


def _planner_task_conflicts(
    snapshot: dict[str, Any], start_date: date, end_date: date
) -> list[dict[str, Any]]:
    start = start_date.isoformat()
    end = end_date.isoformat()
    results = []
    for task_id, task in snapshot["tasks"].items():
        if task.get("status") not in ACTIVE_STATUSES:
            continue
        candidates = [("task", {**task, "id": task_id})]
        for entry in snapshot["planner_entries"].values():
            if entry.get("task_id") == task_id and start <= str(entry.get("date", "")) <= end:
                candidates.append(("planner", {
                    **task,
                    "id": task_id,
                    "start_date": entry["date"],
                    "due_date": entry["date"],
                    "start_time": entry.get("start_time", ""),
                    "end_time": entry.get("end_time", ""),
                }))

        conflicts = []
        seen: set[tuple[str, ...]] = set()
        for source, candidate in candidates:
            warnings = task_schedule_warnings(candidate, snapshot=snapshot)
            warnings += time_away_warnings([("task", candidate)], snapshot=snapshot)
            for warning in warnings:
                if warning["start_date"] > end or warning["end_date"] < start:
                    continue
                conflict = {
                    "source": source,
                    "type": warning["type"],
                    "title": warning["title"],
                    "start_date": warning["start_date"],
                    "end_date": warning["end_date"],
                    "start_time": warning.get("start_time", ""),
                    "end_time": warning.get("end_time", ""),
                    "task_start_time": str(candidate.get("start_time") or ""),
                    "task_end_time": str(candidate.get("end_time") or ""),
                }
                key = tuple(conflict.values())
                if key not in seen:
                    seen.add(key)
                    conflicts.append(conflict)
        if conflicts:
            results.append({
                "task_id": task_id,
                "task_title": str(task.get("title", "")),
                "conflicts": sorted(conflicts, key=lambda item: (
                    item["start_date"], item["start_time"], item["type"], item["title"].casefold()
                )),
            })
    return sorted(results, key=lambda item: (item["task_title"].casefold(), item["task_id"]))


def _eligible_tasks(snapshot: dict[str, Any], target_date: date) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    tasks = snapshot["tasks"]
    already_scheduled = {
        entry.get("task_id")
        for entry in snapshot["planner_entries"].values()
        if str(entry.get("date", ""))[:10] == target_date.isoformat()
        and entry.get("task_id")
    }
    eligible: list[dict[str, Any]] = []
    blocked: list[dict[str, str]] = []
    for task_id, task in tasks.items():
        if task.get("status") not in ACTIVE_STATUSES:
            continue
        task_date = task.get("start_date") or task.get("due_date")
        if task.get("start_time") and task.get("end_time") and task_date == target_date.isoformat():
            blocked.append(
                {
                    "task_id": task_id,
                    "title": str(task.get("title", "")),
                    "reason": "Already scheduled for this date.",
                }
            )
            continue
        start_date = task.get("start_date")
        if start_date and _parse_date(start_date, "task start date") > target_date:
            blocked.append(
                {
                    "task_id": task_id,
                    "title": str(task.get("title", "")),
                    "reason": f"Starts on {start_date}.",
                }
            )
            continue
        if task_id in already_scheduled:
            blocked.append(
                {
                    "task_id": task_id,
                    "title": str(task.get("title", "")),
                    "reason": "Already scheduled for this date.",
                }
            )
            continue
        unresolved = [
            dependency_id
            for dependency_id in task.get("dependencies", [])
            if tasks.get(dependency_id, {}).get("status") != "completed"
        ]
        if unresolved:
            dependency_titles = [
                str(tasks.get(dependency_id, {}).get("title", "Unavailable task"))
                for dependency_id in unresolved
            ]
            blocked.append(
                {
                    "task_id": task_id,
                    "title": str(task.get("title", "")),
                    "reason": "Waiting for: " + ", ".join(dependency_titles),
                }
            )
            continue
        eligible.append(task | {"id": task_id})

    priority_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    eligible.sort(
        key=lambda task: (
            priority_rank.get(str(task.get("priority")), 4),
            task.get("due_date") or "9999-12-31",
            task.get("created_at", ""),
        )
    )
    return eligible[:30], blocked


def _plan_context(
    target_date: date,
    profile: dict[str, Any],
    settings: dict[str, Any],
    eligible_tasks: list[dict[str, Any]],
    constraints: dict[str, Any],
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    task_map = snapshot["tasks"]
    operational_records = []
    for activity in snapshot["operational_activities"].values():
        linked_tasks = [
            task
            for task in task_map.values()
            if task.get("operational_activity_id") == activity.get("id")
        ]
        completed_count = sum(
            task.get("status") == "completed" for task in linked_tasks
        )
        progress = (
            round(completed_count / len(linked_tasks) * 100)
            if activity.get("progress_mode") == "linked_tasks" and linked_tasks
            else activity.get("completion_percent", 0)
        )
        operational_records.append(
            {
                "activity_code": str(activity.get("activity_code", ""))[:80],
                "plan_year": activity.get("plan_year"),
                "title": str(activity.get("title", ""))[:200],
                "strategic_objective": str(
                    activity.get("strategic_objective", "")
                )[:300],
                "operational_objective": str(
                    activity.get("operational_objective", "")
                )[:300],
                "description": str(activity.get("description", ""))[:300],
                "target_date": activity.get("target_date"),
                "status": activity.get("status"),
                "progress_mode": activity.get("progress_mode"),
                "progress_percent": progress,
                "linked_task_count": len(linked_tasks),
                "source_reference": str(activity.get("source_reference", ""))[:200],
            }
        )
    return {
        "language": profile.get("preferred_language", "en"),
        "target_date": target_date.isoformat(),
        "working_hours": {
            "start": profile["work_start"],
            "end": profile["work_end"],
            "timezone": profile.get("timezone", ""),
        },
        "working_preferences": str(settings.get("productivity_preferences", ""))[:500],
        "available_intervals": [
            {
                "start": _time_from_minute(interval["start"]),
                "end": _time_from_minute(interval["end"]),
            }
            for interval in constraints["available_intervals"]
        ],
        "available_minutes": constraints["available_minutes"],
        "busy_intervals": [
            {
                "start": _time_from_minute(interval["start"]),
                "end": _time_from_minute(interval["end"]),
                "title": interval["title"][:160],
                "source": interval["source"],
            }
            for interval in constraints["busy_intervals"]
        ],
        "eligible_tasks": [
            {
                "task_id": task["id"],
                "title": str(task.get("title", ""))[:160],
                "description": str(task.get("description", ""))[:300],
                "operational_activity_id": task.get("operational_activity_id"),
                "operational_activity_title": str(
                    snapshot["operational_activities"]
                    .get(task.get("operational_activity_id"), {})
                    .get("title", "")
                )[:200],
                "priority": task.get("priority"),
                "due_date": task.get("due_date"),
                "status": task.get("status"),
                "dependencies": [
                    {
                        "title": str(task_map.get(dependency_id, {}).get("title", ""))[
                            :160
                        ],
                        "status": task_map.get(dependency_id, {}).get("status"),
                    }
                    for dependency_id in task.get("dependencies", [])
                ],
                "employee_estimate_minutes": task.get(
                    "estimated_duration_minutes"
                ),
                "suggested_block_minutes": min(
                    int(task["estimated_duration_minutes"]),
                    MAX_FOCUS_BLOCK_MINUTES,
                )
                if task.get("estimated_duration_minutes") is not None
                else None,
            }
            for task in eligible_tasks
        ],
        "operational_activities": operational_records[:20],
    }


def _validate_ai_choices(
    response: PlannerAIResponse,
    eligible_tasks: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], int]]:
    task_map = {task["id"]: task for task in eligible_tasks}
    seen: set[str] = set()
    validated: list[tuple[dict[str, Any], int]] = []
    for choice in response.tasks:
        if choice.task_id not in task_map or choice.task_id in seen:
            raise PlanningError(
                "invalid_ai_schedule",
                "The AI returned a task reference that could not be verified. Please try again.",
                502,
            )
        task = task_map[choice.task_id]
        employee_estimate = task.get("estimated_duration_minutes")
        if employee_estimate is not None:
            expected = min(int(employee_estimate), MAX_FOCUS_BLOCK_MINUTES)
            if choice.duration_minutes != expected:
                raise PlanningError(
                    "invalid_ai_schedule",
                    "The AI changed an employee-provided task estimate. Please try again.",
                    502,
                )
        elif not 15 <= choice.duration_minutes <= MAX_FOCUS_BLOCK_MINUTES:
            raise PlanningError(
                "invalid_ai_schedule",
                "The AI returned a duration outside the allowed focus-block range.",
                502,
            )
        seen.add(choice.task_id)
        validated.append((task, choice.duration_minutes))
    return validated


def _build_blocks(
    target_date: date,
    choices: list[tuple[dict[str, Any], int]],
    constraints: dict[str, Any],
    blocked: list[dict[str, str]],
    eligible_tasks: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    cursors = [item["start"] for item in constraints["available_intervals"]]
    focused_minutes = [0 for _ in constraints["available_intervals"]]
    blocks: list[dict[str, Any]] = []
    scheduled_ids: set[str] = set()

    for task, duration in choices:
        scheduled = False
        for index, interval in enumerate(constraints["available_intervals"]):
            cursor = cursors[index]
            remaining = interval["end"] - cursor
            needs_break = (
                focused_minutes[index] > 0
                and focused_minutes[index] + duration > BREAK_AFTER_MINUTES
            )
            break_minutes = BREAK_DURATION_MINUTES if needs_break else 0
            if remaining < duration + break_minutes:
                continue
            if needs_break:
                blocks.append(
                    {
                        "id": str(uuid4()),
                        "task_id": None,
                        "title": "Break",
                        "date": target_date.isoformat(),
                        "start_time": _time_from_minute(cursor),
                        "end_time": _time_from_minute(cursor + BREAK_DURATION_MINUTES),
                        "duration_minutes": BREAK_DURATION_MINUTES,
                        "kind": "break",
                        "estimated_duration_minutes": None,
                        "estimated_by_ai": False,
                    }
                )
                cursor += BREAK_DURATION_MINUTES
                focused_minutes[index] = 0
            estimated_minutes = task.get("estimated_duration_minutes")
            blocks.append(
                {
                    "id": str(uuid4()),
                    "task_id": task["id"],
                    "title": str(task.get("title", "")),
                    "date": target_date.isoformat(),
                    "start_time": _time_from_minute(cursor),
                    "end_time": _time_from_minute(cursor + duration),
                    "duration_minutes": duration,
                    "kind": "task",
                    "estimated_duration_minutes": estimated_minutes or duration,
                    "estimated_by_ai": estimated_minutes is None,
                }
            )
            cursors[index] = cursor + duration
            focused_minutes[index] += duration
            scheduled_ids.add(task["id"])
            scheduled = True
            break
        if not scheduled:
            blocked.append(
                {
                    "task_id": task["id"],
                    "title": str(task.get("title", "")),
                    "reason": "The task does not fit in the remaining available time.",
                }
            )

    selected_ids = {task["id"] for task, _ in choices}
    for task in eligible_tasks:
        if task["id"] not in selected_ids:
            blocked.append(
                {
                    "task_id": task["id"],
                    "title": str(task.get("title", "")),
                    "reason": "Not included in the proposed focus list.",
                }
            )
    return blocks, blocked


def _created_at() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def generate_proposal(target_date: date) -> dict[str, Any]:
    state = get_state()
    snapshot = _state_snapshot(state)
    profile = snapshot["profile"]
    settings = snapshot["settings"]
    constraints = _day_constraints(snapshot, target_date)
    eligible_tasks, blocked = _eligible_tasks(snapshot, target_date)
    if not eligible_tasks:
        raise PlanningError(
            "no_schedulable_tasks",
            "There are no eligible active tasks to plan for this date. Check task status and dependencies.",
        )

    if constraints["available_minutes"] == 0:
        response = PlannerAIResponse(
            summary="No working time remains after your recorded commitments.",
            tasks=[],
        )
    else:
        ai_context = _plan_context(
            target_date,
            profile,
            settings,
            eligible_tasks,
            constraints,
            snapshot,
        )
        response = propose_task_order(ai_context)

    choices = _validate_ai_choices(response, eligible_tasks)
    blocks, unscheduled = _build_blocks(
        target_date,
        choices,
        constraints,
        blocked,
        eligible_tasks,
    )
    proposal = {
        "id": str(uuid4()),
        "target_date": target_date.isoformat(),
        "summary": response.summary,
        "blocks": blocks,
        "unscheduled_tasks": unscheduled,
        "created_at": _created_at(),
    }
    with state.lock:
        if len(state.planner_proposals) >= 25:
            oldest_id = min(
                state.planner_proposals,
                key=lambda proposal_id: state.planner_proposals[proposal_id][
                    "created_at"
                ],
            )
            state.planner_proposals.pop(oldest_id)
        state.planner_proposals[proposal["id"]] = deepcopy(proposal)
    return proposal


def _validate_schedule_blocks(
    snapshot: dict[str, Any],
    target_date: date,
    blocks: list[dict[str, Any]],
    constraints: dict[str, Any],
) -> None:
    task_map = snapshot["tasks"]
    intervals: list[tuple[int, int]] = []
    task_ids: set[str] = set()
    for block in blocks:
        try:
            start = _minute(time.fromisoformat(str(block["start_time"])))
            end = _minute(time.fromisoformat(str(block["end_time"])))
        except (KeyError, ValueError) as error:
            raise PlanningError(
                "invalid_schedule_time",
                "Every schedule block needs a valid start and end time.",
            ) from error
        if (
            block.get("date") != target_date.isoformat()
            or start >= end
            or start < constraints["work_start"]
            or end > constraints["work_end"]
        ):
            raise PlanningError(
                "schedule_outside_working_hours",
                "A schedule block falls outside your configured working hours.",
            )
        if end - start != int(block.get("duration_minutes", 0)):
            raise PlanningError(
                "invalid_schedule_duration",
                "A schedule block's duration does not match its start and end times.",
            )
        for busy in constraints["busy_intervals"]:
            if start < busy["end"] and end > busy["start"]:
                raise PlanningError(
                    "schedule_conflict",
                    f"A schedule block conflicts with recorded {busy['source']}.",
                    409,
                )
        if block.get("kind") == "task":
            task_id = block.get("task_id")
            task = task_map.get(task_id)
            if not task or task.get("status") not in ACTIVE_STATUSES:
                raise PlanningError(
                    "task_unavailable",
                    "A proposed task is no longer available for scheduling.",
                    409,
                )
            if task_id in task_ids:
                raise PlanningError(
                    "duplicate_scheduled_task",
                    "A task can appear only once in a daily schedule.",
                )
            unresolved = [
                dependency_id
                for dependency_id in task.get("dependencies", [])
                if task_map.get(dependency_id, {}).get("status") != "completed"
            ]
            if unresolved:
                raise PlanningError(
                    "dependency_incomplete",
                    "Complete a task's dependencies before scheduling it.",
                    409,
                )
            task_ids.add(str(task_id))
        elif block.get("kind") != "break" or block.get("task_id") is not None:
            raise PlanningError(
                "invalid_schedule_block",
                "The schedule contains an unsupported block type.",
            )
        intervals.append((start, end))

    intervals.sort()
    if any(current[0] < previous[1] for previous, current in zip(intervals, intervals[1:])):
        raise PlanningError(
            "schedule_conflict",
            "Schedule blocks cannot overlap.",
            409,
        )


def _proposal_for_update(proposal_id: str) -> dict[str, Any]:
    state = get_state()
    proposal = state.planner_proposals.get(proposal_id)
    if proposal is None:
        raise PlanningError("proposal_not_found", "The schedule proposal was not found.", 404)
    return proposal


def _validate_proposal(snapshot: dict[str, Any], proposal: dict[str, Any]) -> None:
    if proposal.get("kind") != "weekly":
        target = _parse_date(proposal["target_date"], "planner proposal")
        _validate_schedule_blocks(snapshot, target, proposal["blocks"], _day_constraints(snapshot, target))
        return
    if not proposal["blocks"]:
        raise PlanningError("no_schedulable_tasks", "There are no proposed work blocks to approve.")
    dates = sorted({block["date"] for block in proposal["blocks"]})
    planned_dates = {day["date"] for day in proposal["days"]}
    already_planned = {
        entry.get("task_id") for entry in snapshot["planner_entries"].values()
        if entry.get("date") in planned_dates and _active_record(entry)
    }
    task_ids: set[str] = set()
    for day in dates:
        target = _parse_date(day, "planner proposal")
        blocks = [block for block in proposal["blocks"] if block["date"] == day]
        for block in blocks:
            if block.get("kind") != "task":
                continue
            task_id = block["task_id"]
            task = snapshot["tasks"].get(task_id, {})
            timed_date = task.get("start_date") or task.get("due_date")
            if task_id in task_ids or task_id in already_planned or (
                task.get("start_time") and task.get("end_time") and timed_date in planned_dates
            ):
                raise PlanningError("task_unavailable", "A proposed task is already scheduled in the selected working days.", 409)
            if task.get("start_date") and _parse_date(task["start_date"], "task start date") > target:
                raise PlanningError("task_unavailable", "A proposed task starts after its scheduled date.", 409)
            task_ids.add(task_id)
        _validate_schedule_blocks(snapshot, target, blocks, _day_constraints(snapshot, target))


def preview_proposal_change(
    proposal_id: str, block_id: str, start_time: time | None = None,
    duration_minutes: int | None = None, target_block_id: str | None = None,
) -> dict[str, Any]:
    state = get_state()
    with state.lock:
        proposal = deepcopy(_proposal_for_update(proposal_id))
        snapshot = _state_snapshot(state)
    blocks = proposal["blocks"]
    block = next((item for item in blocks if item["id"] == block_id), None)
    if block is None:
        raise PlanningError("block_not_found", "The proposed block was not found.", 404)
    if target_block_id is not None:
        target = next((item for item in blocks if item["id"] == target_block_id), None)
        if target is None or target is block or target["date"] != block["date"]:
            raise PlanningError("block_not_found", "Choose two different proposed blocks.", 404)
        block["start_time"], target["start_time"] = target["start_time"], block["start_time"]
        changed = [block, target]
    else:
        if start_time is None:
            raise PlanningError("validation_error", "Enter a valid start time and duration.")
        block["start_time"] = _time_from_minute(_minute(start_time))
        if duration_minutes is not None:
            block["duration_minutes"] = duration_minutes
        changed = [block]
    for item in changed:
        end = _minute(_parse_time(item["start_time"], "schedule block")) + int(item["duration_minutes"])
        if end >= 1440:
            return {"conflicts": [], "validation_error": {
                "code": "schedule_outside_working_hours",
                "message": "A schedule block falls outside your configured working hours.",
            }}
        item["end_time"] = _time_from_minute(end)

    target_date = _parse_date(block["date"], "planner proposal")
    blocks = [item for item in blocks if item["date"] == block["date"]]
    conflicts: list[dict[str, Any]] = []
    for item in blocks:
        start = _minute(_parse_time(item["start_time"], "schedule block"))
        end = _minute(_parse_time(item["end_time"], "schedule block"))
        for other in blocks:
            if other is item:
                continue
            other_start = _minute(_parse_time(other["start_time"], "schedule block"))
            other_end = _minute(_parse_time(other["end_time"], "schedule block"))
            if start < other_end and end > other_start:
                conflicts.append({
                    "block_id": item["id"], "block_title": item["title"],
                    "type": "proposal", "title": other["title"],
                    "start_time": other["start_time"], "end_time": other["end_time"],
                    "blocking": True,
                })
        if item.get("kind") == "task":
            candidate = {
                "id": item.get("task_id"), "status": "in_progress",
                "start_date": block["date"], "due_date": block["date"],
                "start_time": item["start_time"], "end_time": item["end_time"],
            }
            for warning in task_schedule_warnings(candidate, snapshot=snapshot):
                if warning["type"] == "task" and not warning["start_time"]:
                    conflicts.append({**warning, "block_id": item["id"],
                                      "block_title": item["title"], "blocking": False})

    validation_error = None
    try:
        constraints = _day_constraints(snapshot, target_date)
        for item in blocks:
            start = _minute(_parse_time(item["start_time"], "schedule block"))
            end = _minute(_parse_time(item["end_time"], "schedule block"))
            for busy in constraints["individual_busy_intervals"]:
                if start < busy["end"] and end > busy["start"]:
                    conflicts.append({
                        "block_id": item["id"], "block_title": item["title"],
                        "type": busy["source"], "title": busy["title"],
                        "start_time": _time_from_minute(busy["start"]),
                        "end_time": _time_from_minute(busy["end"]), "blocking": True,
                    })
        _validate_schedule_blocks(snapshot, target_date, blocks, constraints)
    except PlanningError as error:
        validation_error = {"code": error.code, "message": error.message}
        if error.code in {"public_holiday", "recorded_leave"}:
            away_snapshot = {**snapshot,
                "public_holidays": {k: v for k, v in snapshot["public_holidays"].items() if _active_record(v)},
                "leave_records": {k: v for k, v in snapshot["leave_records"].items() if _active_record(v)}}
            for item in blocks:
                for warning in time_away_warnings([("meeting", {
                    "title": item["title"], "date": block["date"],
                })], snapshot=away_snapshot):
                    conflicts.append({**warning, "block_id": item["id"],
                                      "block_title": item["title"], "blocking": True})
    return {"conflicts": conflicts, "validation_error": validation_error}


def update_proposal_block(
    proposal_id: str,
    block_id: str,
    start_time: time,
    duration_minutes: int | None = None,
) -> dict[str, Any]:
    state = get_state()
    with state.lock:
        proposal = deepcopy(_proposal_for_update(proposal_id))
        block = next(
            (item for item in proposal["blocks"] if item["id"] == block_id),
            None,
        )
        if block is None:
            raise PlanningError("block_not_found", "The proposed block was not found.", 404)
        duration = duration_minutes if duration_minutes is not None else int(block["duration_minutes"])
        start_minute = _minute(start_time)
        if start_minute + duration >= 24 * 60:
            raise PlanningError("schedule_outside_working_hours", "A schedule block falls outside your configured working hours.")
        if duration_minutes is not None and duration != int(block["duration_minutes"]):
            block["duration_minutes"] = duration
            block["estimated_by_ai"] = False
        block["start_time"] = _time_from_minute(start_minute)
        block["end_time"] = _time_from_minute(start_minute + duration)
        snapshot = _state_snapshot(state)
        _validate_proposal(snapshot, proposal)
        state.planner_proposals[proposal_id] = proposal
        return deepcopy(proposal)


def swap_proposal_blocks(
    proposal_id: str,
    block_id: str,
    target_block_id: str,
) -> dict[str, Any]:
    state = get_state()
    with state.lock:
        proposal = deepcopy(_proposal_for_update(proposal_id))
        source = next((item for item in proposal["blocks"] if item["id"] == block_id), None)
        target = next(
            (item for item in proposal["blocks"] if item["id"] == target_block_id),
            None,
        )
        if source is None or target is None or source is target or source["date"] != target["date"]:
            raise PlanningError("block_not_found", "Choose two different proposed blocks.", 404)
        source_start, target_start = source["start_time"], target["start_time"]
        source["start_time"] = target_start
        source["end_time"] = _time_from_minute(
            _minute(time.fromisoformat(target_start)) + int(source["duration_minutes"])
        )
        target["start_time"] = source_start
        target["end_time"] = _time_from_minute(
            _minute(time.fromisoformat(source_start)) + int(target["duration_minutes"])
        )
        snapshot = _state_snapshot(state)
        _validate_proposal(snapshot, proposal)
        state.planner_proposals[proposal_id] = proposal
        return deepcopy(proposal)


def approve_proposal(
    proposal_id: str,
    expected_target_date: str | None = None,
    expected_blocks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    state = get_state()
    with state.lock:
        proposal = deepcopy(_proposal_for_update(proposal_id))
        if expected_blocks is not None and (
            proposal["blocks"] != expected_blocks
            or proposal["target_date"] != expected_target_date
        ):
            raise PlanningError(
                "proposal_changed",
                "The proposal changed. Please review it and try again.",
                409,
            )
        snapshot = _state_snapshot(state)
        _validate_proposal(snapshot, proposal)
        created_entries = []
        for block in proposal["blocks"]:
            entry = {
                **block,
                "proposal_id": proposal_id,
                "created_at": _created_at(),
                "updated_at": _created_at(),
            }
            state.planner_entries[entry["id"]] = entry
            created_entries.append(entry.copy())
        state.planner_proposals.pop(proposal_id, None)
    return {"proposal_id": proposal_id, "entries": created_entries}


def reject_proposal(proposal_id: str) -> bool:
    state = get_state()
    with state.lock:
        return state.planner_proposals.pop(proposal_id, None) is not None


def reschedule_entry(entry_id: str, start_time: time) -> dict[str, Any] | None:
    state = get_state()
    with state.lock:
        existing = state.planner_entries.get(entry_id)
        if existing is None:
            return None
        entry = dict(existing)
        target_date = _parse_date(entry.get("date"), "planner entry")
        duration = int(entry.get("duration_minutes", 0))
        if duration < 1:
            raise PlanningError(
                "availability_data_invalid",
                "The scheduled block has an invalid duration and cannot be moved.",
                409,
            )
        entry["start_time"] = start_time.isoformat(timespec="minutes")
        entry["end_time"] = _time_from_minute(_minute(start_time) + duration)
        snapshot = _state_snapshot(state)
        constraints = _day_constraints(snapshot, target_date, {entry_id})
        _validate_schedule_blocks(snapshot, target_date, [entry], constraints)
        entry["updated_at"] = _created_at()
        state.planner_entries[entry_id] = entry
        return entry.copy()


def swap_entries(entry_id: str, target_entry_id: str) -> list[dict[str, Any]]:
    state = get_state()
    with state.lock:
        source = state.planner_entries.get(entry_id)
        target = state.planner_entries.get(target_entry_id)
        if source is None or target is None or entry_id == target_entry_id:
            raise PlanningError("entry_not_found", "Choose two different scheduled blocks.", 404)
        if source.get("date") != target.get("date"):
            raise PlanningError(
                "different_schedule_dates",
                "Drag-and-drop rescheduling is available between blocks on the same date.",
            )
        source_updated = dict(source)
        target_updated = dict(target)
        source_start, target_start = source["start_time"], target["start_time"]
        source_updated["start_time"] = target_start
        target_updated["start_time"] = source_start
        source_updated["end_time"] = _time_from_minute(
            _minute(time.fromisoformat(target_start))
            + int(source_updated["duration_minutes"])
        )
        target_updated["end_time"] = _time_from_minute(
            _minute(time.fromisoformat(source_start))
            + int(target_updated["duration_minutes"])
        )
        target_date = _parse_date(source.get("date"), "planner entry")
        snapshot = _state_snapshot(state)
        constraints = _day_constraints(
            snapshot, target_date, {entry_id, target_entry_id}
        )
        _validate_schedule_blocks(
            snapshot, target_date, [source_updated, target_updated], constraints
        )
        source_updated["updated_at"] = _created_at()
        target_updated["updated_at"] = _created_at()
        state.planner_entries[entry_id] = source_updated
        state.planner_entries[target_entry_id] = target_updated
        return [source_updated.copy(), target_updated.copy()]


def delete_planner_entry(entry_id: str) -> bool:
    state = get_state()
    with state.lock:
        return state.planner_entries.pop(entry_id, None) is not None
