from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.services.calendar_service import detect_leave_conflicts, holidays_for_profile
from app.state import get_state

ACTIVE_STATUSES = {"not_started", "in_progress", "on_hold"}
PRIORITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _record_date(value: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _completion_date(value: object, timezone_name: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        completed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if completed.tzinfo and isinstance(timezone_name, str) and timezone_name:
            try:
                completed = completed.astimezone(ZoneInfo(timezone_name))
            except (ValueError, KeyError):
                pass
        return completed.date()
    except ValueError:
        return None


def _task_analytics(tasks: list[dict[str, object]], today: date, timezone_name: object) -> dict[str, object]:
    due = [
        task for task in tasks
        if task.get("status") != "cancelled"
        and (due_date := _record_date(task.get("due_date"))) is not None
        and due_date < today
    ]
    on_time = sum(
        task.get("status") == "completed"
        and (completed := _completion_date(task.get("completed_at"), timezone_name)) is not None
        and completed <= _record_date(task.get("due_date"))
        for task in due
    )
    tracked = [
        task for task in tasks
        if task.get("estimated_duration_minutes") is not None
        and task.get("actual_duration_minutes") is not None
    ]
    variance = (
        round(sum(
            int(task["actual_duration_minutes"]) - int(task["estimated_duration_minutes"])
            for task in tracked
        ) / len(tracked))
        if tracked else None
    )
    return {
        "due_tasks": len(due),
        "on_time_tasks": on_time,
        "on_time_rate": round(on_time / len(due) * 100) if due else None,
        "tracked_tasks": len(tracked),
        "average_variance_minutes": variance,
    }


def _current_date(timezone_name: object) -> date:
    if isinstance(timezone_name, str) and timezone_name:
        try:
            return datetime.now(ZoneInfo(timezone_name)).date()
        except (ValueError, KeyError):
            pass
    return date.today()


def _record_date_for_week(task: dict[str, object], week_start: date, week_end: date) -> bool:
    values = [
        _record_date(task.get("start_date")),
        _record_date(task.get("due_date")),
        _record_date(task.get("created_at")),
        _record_date(task.get("completed_at")),
    ]
    return any(value is not None and week_start <= value <= week_end for value in values)


def _upcoming_records(
    records: dict[str, dict[str, object]],
    today: date,
    date_fields: tuple[str, ...],
    excluded_statuses: set[str] | None = None,
) -> list[dict[str, object]]:
    excluded_statuses = excluded_statuses or set()
    upcoming = []
    for record in records.values():
        if str(record.get("status", "")).casefold() in excluded_statuses:
            continue
        event_date = next(
            (
                parsed
                for field in date_fields
                if (parsed := _record_date(record.get(field))) is not None
            ),
            None,
        )
        if event_date is not None and event_date >= today:
            upcoming.append({**record, "dashboard_date": event_date.isoformat()})
    return sorted(
        upcoming,
        key=lambda record: (record["dashboard_date"], str(record.get("start_time", ""))),
    )


def build_dashboard(status: str = "", priority: str = "") -> dict[str, object]:
    state = get_state()
    with state.lock:
        profile = state.profile.copy()
        tasks = [task.copy() for task in state.tasks.values()]
        planner_entries = [entry.copy() for entry in state.planner_entries.values()]
        meetings = [
            {**meeting, "id": meeting.get("id", meeting_id)}
            for meeting_id, meeting in state.meetings.items()
        ]
        holidays = [holiday.copy() for holiday in state.public_holidays.values()]
        leave_records = [
            {**leave, "id": leave.get("id", leave_id)}
            for leave_id, leave in state.leave_records.items()
        ]

    all_tasks = tasks
    tasks = [
        task for task in tasks
        if (not status or task.get("status") == status)
        and (not priority or task.get("priority") == priority)
    ]
    holidays = holidays_for_profile(holidays, profile)
    today = _current_date(profile.get("timezone"))
    active_tasks = [task for task in tasks if task["status"] in ACTIVE_STATUSES]
    completed_tasks = [task for task in tasks if task["status"] == "completed"]
    cancelled_count = sum(task["status"] == "cancelled" for task in tasks)
    overdue_tasks = [
        task
        for task in active_tasks
        if (due_date := _record_date(task.get("due_date"))) is not None and due_date < today
    ]
    due_today = [
        task
        for task in active_tasks
        if _record_date(task.get("due_date")) == today
    ]
    upcoming_deadlines = [
        task
        for task in active_tasks
        if (due_date := _record_date(task.get("due_date"))) is not None
        and today <= due_date <= today + timedelta(days=7)
    ]
    upcoming_deadlines.sort(
        key=lambda task: (task["due_date"], PRIORITY_RANK[task["priority"]])
    )

    focus_tasks = sorted(
        active_tasks,
        key=lambda task: (
            0
            if (due_date := _record_date(task.get("due_date"))) is not None
            and due_date < today
            else 1,
            PRIORITY_RANK[task["priority"]],
            task["due_date"] is None,
            task["due_date"] or "9999-12-31",
            task["created_at"],
        ),
    )[:3]
    for task in focus_tasks:
        due_date = _record_date(task.get("due_date"))
        if due_date is not None and due_date < today:
            task["focus_reason"] = "Overdue"
        elif task["priority"] in {"critical", "high"}:
            task["focus_reason"] = f"{task['priority'].title()} priority"
        elif due_date is not None:
            task["focus_reason"] = "Upcoming deadline"
        else:
            task["focus_reason"] = "Active task"

    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)
    weekly_tasks = [
        task
        for task in tasks
        if _record_date_for_week(task, week_start, week_end)
        and task["status"] != "cancelled"
    ]
    completed_this_week = sum(
        task["status"] == "completed"
        and (completed_date := _record_date(task.get("completed_at"))) is not None
        and week_start <= completed_date <= week_end
        for task in weekly_tasks
    )
    weekly_percent = (
        round(completed_this_week / len(weekly_tasks) * 100)
        if weekly_tasks
        else None
    )

    countable_tasks = len(active_tasks) + len(completed_tasks)
    completion_rate = (
        round(len(completed_tasks) / countable_tasks * 100)
        if countable_tasks
        else None
    )
    in_progress_tasks = [task for task in tasks if task["status"] == "in_progress"]
    recorded_progress = [
        int(task["completion_percent"])
        for task in in_progress_tasks
        if task.get("completion_percent") is not None
    ]
    high_priority_count = sum(
        task["priority"] in {"critical", "high"} for task in active_tasks
    )

    upcoming_meetings = _upcoming_records(
        {str(index): meeting for index, meeting in enumerate(meetings)},
        today,
        ("date", "start_date"),
        {"cancelled", "completed"},
    )
    all_active = [task for task in all_tasks if task.get("status") in ACTIVE_STATUSES]
    overdue_records = sorted(
        (task for task in all_active
         if (due_date := _record_date(task.get("due_date"))) is not None and due_date < today),
        key=lambda task: (task["due_date"], PRIORITY_RANK.get(str(task.get("priority")), 4)),
    )
    due_today_records = sorted(
        (task for task in all_active if _record_date(task.get("due_date")) == today),
        key=lambda task: PRIORITY_RANK.get(str(task.get("priority")), 4),
    )
    meeting_records = [meeting for meeting in upcoming_meetings if meeting["dashboard_date"] == today.isoformat()]
    alerts = []
    for kind, records in (("overdue", overdue_records), ("due_today", due_today_records), ("meetings_today", meeting_records)):
        if records:
            alerts.append({
                "type": kind,
                "count": len(records),
                "items": [
                    {
                        "id": record.get("id"),
                        "title": record.get("title", ""),
                        "date": record.get("dashboard_date") if kind == "meetings_today" else record.get("due_date"),
                        "priority": record.get("priority") if kind != "meetings_today" else None,
                        "start_time": record.get("start_time") or None,
                        "end_time": record.get("end_time") or None,
                    }
                    for record in records
                ],
            })
    today_schedule = [
        entry
        for entry in planner_entries
        if any(
            _record_date(entry.get(field)) == today
            for field in ("date", "scheduled_date", "start_date")
        )
    ]
    today_schedule.sort(key=lambda entry: str(entry.get("start_time", "")))
    upcoming_holidays = []
    for holiday in holidays:
        holiday_start = _record_date(holiday.get("date"))
        holiday_end = _record_date(holiday.get("end_date") or holiday.get("date"))
        if holiday_start is not None and holiday_end is not None and holiday_end >= today:
            upcoming_holidays.append({**holiday, "dashboard_date": holiday_start.isoformat()})
    upcoming_holidays.sort(key=lambda holiday: holiday["dashboard_date"])
    upcoming_holidays = upcoming_holidays[:5]
    upcoming_leave = []
    for leave in leave_records:
        if str(leave.get("status", "")).casefold() in {"cancelled", "rejected"}:
            continue
        leave_start = _record_date(leave.get("start_date") or leave.get("date"))
        leave_end = _record_date(leave.get("end_date") or leave.get("start_date") or leave.get("date"))
        if leave_start is None or leave_end is None or leave_end < today:
            continue
        conflicts = detect_leave_conflicts(
            leave_start,
            leave_end,
            excluded_leave_id=str(leave.get("id", "")),
        )
        upcoming_leave.append(
            {
                **leave,
                "dashboard_date": max(leave_start, today).isoformat(),
                "pre_leave_readiness": (
                    f"Review {len(conflicts)} recorded conflict"
                    f"{'s' if len(conflicts) != 1 else ''}"
                    if conflicts
                    else "No recorded conflicts found in this period"
                ),
            }
        )
    upcoming_leave.sort(key=lambda leave: (leave["dashboard_date"], str(leave.get("description", ""))))
    upcoming_leave = upcoming_leave[:5]

    recommendations: list[str] = []
    if overdue_tasks:
        recommendations.append(
            f"Review {len(overdue_tasks)} overdue task"
            f"{'s' if len(overdue_tasks) != 1 else ''} and adjust deadlines or priorities."
        )
    if len(due_today) > 3:
        recommendations.append(
            f"{len(due_today)} tasks are due today; check that the workload is realistic."
        )
    if not tasks and all_tasks:
        recommendations.append("No tasks match the selected filters.")
    elif not active_tasks:
        recommendations.append("Add a task to start building a work plan from your own records.")
    elif not recommendations and upcoming_deadlines:
        recommendations.append(
            f"Prepare for the {len(upcoming_deadlines)} deadline"
            f"{'s' if len(upcoming_deadlines) != 1 else ''} due within the next seven days."
        )
    elif not recommendations:
        recommendations.append("Review your task priorities and keep your next steps current.")

    full_name = str(profile.get("full_name", "")).strip()
    welcome = f"Welcome back, {full_name}." if full_name else "Welcome to your workspace."
    if not tasks and all_tasks:
        pulse = "No tasks match the selected filters."
    elif not tasks:
        pulse = "No tasks are on your list yet. Add a task to get a briefing based on your work."
    else:
        pulse = (
            f"You have {len(active_tasks)} active task"
            f"{'s' if len(active_tasks) != 1 else ''}, "
            f"{len(overdue_tasks)} overdue, and {len(due_today)} due today."
        )

    return {
        "current_date": today.isoformat(),
        "welcome": welcome,
        "morning_pulse": {
            "text": pulse,
            "source": "rules_based",
        },
        "task_summary": {
            "total": len(tasks),
            "completed": len(completed_tasks),
            "pending": len(active_tasks),
            "cancelled": cancelled_count,
            "overdue": len(overdue_tasks),
            "high_priority": high_priority_count,
        },
        "focus_tasks": focus_tasks,
        "upcoming_deadlines": upcoming_deadlines[:5],
        "upcoming_meetings": upcoming_meetings[:5],
        "today_schedule": today_schedule[:8],
        "weekly_progress": {
            "completed": completed_this_week,
            "total": len(weekly_tasks),
            "percent": weekly_percent,
        },
        "productivity": {
            "completion_rate": completion_rate,
            "in_progress_completion": {
                "average": round(sum(recorded_progress) / len(recorded_progress), 1) if recorded_progress else None,
                "recorded": len(recorded_progress),
                "total": len(in_progress_tasks),
            },
            "completed_this_week": completed_this_week,
            "overdue": len(overdue_tasks),
            "cancelled": cancelled_count,
        },
        "upcoming_holidays": upcoming_holidays,
        "upcoming_leave": upcoming_leave,
        "recommendations": recommendations,
        "recommendations_source": "rules_based",
        "alerts": alerts,
        "analytics": _task_analytics(tasks, today, profile.get("timezone")),
    }
