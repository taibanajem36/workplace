from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.state import get_state

GoalMetric = Literal["completed_tasks", "tracked_minutes"]
GoalPeriod = Literal["weekly", "monthly"]
ACTIVE_STATUSES = {"not_started", "in_progress", "on_hold"}
MAX_GOALS = 50

GOAL_METRIC_LABELS = {
    "completed_tasks": "Completed tasks",
    "tracked_minutes": "Tracked minutes from completed tasks",
}


class ProductivityGoalInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    target_date: date
    priority: Literal["critical", "high", "medium", "low"]
    category: Literal["operational", "project", "administration", "meeting_follow_up", "other"]
    status: Literal["not_started", "in_progress", "on_hold", "completed", "cancelled"]


class LegacyProductivityGoalInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    metric: GoalMetric
    period: GoalPeriod
    target_value: int = Field(ge=1, le=100_000, strict=True)


class ProductivityError(ValueError):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _record_date(value: object, timezone_name: str = "") -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        if "T" in value:
            recorded_at = datetime.fromisoformat(
                value[:-1] + "+00:00" if value.endswith("Z") else value
            )
            if recorded_at.tzinfo and timezone_name:
                try:
                    recorded_at = recorded_at.astimezone(ZoneInfo(timezone_name))
                except (ValueError, ZoneInfoNotFoundError):
                    pass
            return recorded_at.date()
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _today(timezone_name: object) -> date:
    if isinstance(timezone_name, str) and timezone_name:
        try:
            return datetime.now(ZoneInfo(timezone_name)).date()
        except (ValueError, ZoneInfoNotFoundError):
            pass
    return date.today()


def _period_bounds(period: GoalPeriod, today: date) -> tuple[date, date]:
    if period == "weekly":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=6)
    start = today.replace(day=1)
    next_month = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    return start, next_month - timedelta(days=1)


def _periods(period: GoalPeriod, count: int, today: date) -> list[tuple[date, date]]:
    current_start, current_end = _period_bounds(period, today)
    ranges = []
    for offset in range(count - 1, -1, -1):
        if period == "weekly":
            start = current_start - timedelta(days=offset * 7)
            ranges.append((start, start + timedelta(days=6)))
        else:
            month_index = current_start.year * 12 + current_start.month - 1 - offset
            year, month_zero = divmod(month_index, 12)
            start = date(year, month_zero + 1, 1)
            next_month = (
                start.replace(year=year + 1, month=1)
                if start.month == 12
                else start.replace(month=start.month + 1)
            )
            ranges.append((start, next_month - timedelta(days=1)))
    return ranges


def _completed_in_period(
    tasks: list[dict[str, Any]],
    start: date,
    end: date,
    timezone_name: str = "",
) -> list[dict[str, Any]]:
    return [
        task
        for task in tasks
        if task.get("status") == "completed"
        and (
            completed_on := _record_date(task.get("completed_at"), timezone_name)
        )
        is not None
        and start <= completed_on <= end
    ]


def _goal_progress(
    goal: dict[str, Any],
    tasks: list[dict[str, Any]],
    today: date,
    timezone_name: str,
) -> dict[str, Any]:
    if "metric" not in goal:
        return goal
    start, end = _period_bounds(goal["period"], today)
    completed = _completed_in_period(tasks, start, end, timezone_name)
    if goal["metric"] == "completed_tasks":
        current_value = len(completed)
    else:
        current_value = sum(
            int(task.get("actual_duration_minutes") or 0) for task in completed
        )
    progress_percent = min(
        100,
        round(current_value / goal["target_value"] * 100),
    )
    return {
        **goal,
        "metric_label": GOAL_METRIC_LABELS[goal["metric"]],
        "current_value": current_value,
        "remaining_value": max(0, goal["target_value"] - current_value),
        "progress_percent": progress_percent,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
    }


def _snapshot() -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    str,
]:
    state = get_state()
    with state.lock:
        tasks = [dict(task) for task in state.tasks.values()]
        goals = [dict(goal) for goal in state.productivity_goals.values()]
        meetings = [dict(meeting) for meeting in state.meetings.values()]
        timezone_name = str(state.profile.get("timezone", ""))
    return tasks, goals, meetings, timezone_name


def list_goals() -> list[dict[str, Any]]:
    tasks, goals, _, timezone_name = _snapshot()
    today = _today(timezone_name)
    goals.sort(key=lambda goal: (goal.get("created_at", ""), goal.get("title", "")))
    return [
        _goal_progress(goal, tasks, today, timezone_name)
        for goal in goals
    ]


def create_goal(payload: object) -> dict[str, Any]:
    model = LegacyProductivityGoalInput if isinstance(payload, dict) and "metric" in payload else ProductivityGoalInput
    validated = model.model_validate(payload)
    goal = validated.model_dump(mode="json")
    now = _now_utc()
    goal.update(
        {
            "id": str(uuid4()),
            "created_at": now,
            "updated_at": now,
        }
    )
    state = get_state()
    with state.lock:
        if len(state.productivity_goals) >= MAX_GOALS:
            raise ProductivityError(
                "goal_limit_reached",
                "A running session may contain no more than 50 productivity goals.",
                409,
            )
        state.productivity_goals[goal["id"]] = goal
    return next(item for item in list_goals() if item["id"] == goal["id"])


def update_goal(goal_id: str, payload: object) -> dict[str, Any] | None:
    model = LegacyProductivityGoalInput if isinstance(payload, dict) and "metric" in payload else ProductivityGoalInput
    validated = model.model_validate(payload)
    fields = validated.model_dump(mode="json")
    state = get_state()
    with state.lock:
        existing = state.productivity_goals.get(goal_id)
        if existing is None:
            return None
        updated = {
            **fields,
            "id": goal_id,
            "created_at": existing["created_at"],
            "updated_at": _now_utc(),
        }
        state.productivity_goals[goal_id] = updated
    return next(item for item in list_goals() if item["id"] == goal_id)


def delete_goal(goal_id: str) -> bool:
    state = get_state()
    with state.lock:
        return state.productivity_goals.pop(goal_id, None) is not None


def _duration_tracking(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    tracked = [
        task
        for task in tasks
        if task.get("estimated_duration_minutes") is not None
        and task.get("actual_duration_minutes") is not None
    ]
    if not tracked:
        return {
            "sample_count": 0,
            "average_estimated_minutes": None,
            "average_actual_minutes": None,
            "average_variance_minutes": None,
        }
    average_estimate = round(
        sum(int(task["estimated_duration_minutes"]) for task in tracked) / len(tracked)
    )
    average_actual = round(
        sum(int(task["actual_duration_minutes"]) for task in tracked) / len(tracked)
    )
    return {
        "sample_count": len(tracked),
        "average_estimated_minutes": average_estimate,
        "average_actual_minutes": average_actual,
        "average_variance_minutes": average_actual - average_estimate,
    }


def _meeting_workload(
    meetings: list[dict[str, Any]],
    today: date,
) -> dict[str, Any]:
    days: dict[str, dict[str, Any]] = {}
    for meeting in meetings:
        meeting_date = _record_date(meeting.get("date"))
        if (
            meeting.get("status") not in {"scheduled", "rescheduled"}
            or meeting_date is None
            or not today <= meeting_date <= today + timedelta(days=7)
        ):
            continue
        start = datetime.strptime(str(meeting["start_time"]), "%H:%M")
        end = datetime.strptime(str(meeting["end_time"]), "%H:%M")
        duration_minutes = int((end - start).total_seconds() // 60)
        date_key = meeting_date.isoformat()
        day = days.setdefault(
            date_key,
            {"date": date_key, "meeting_count": 0, "meeting_minutes": 0},
        )
        day["meeting_count"] += 1
        day["meeting_minutes"] += duration_minutes
    by_day = [days[key] for key in sorted(days)]
    return {
        "scheduled_meetings_next_seven_days": sum(
            day["meeting_count"] for day in by_day
        ),
        "meeting_minutes_next_seven_days": sum(
            day["meeting_minutes"] for day in by_day
        ),
        "meeting_counts_by_day": by_day,
    }


def productivity_summary() -> dict[str, Any]:
    tasks, goals, meetings, timezone_name = _snapshot()
    today = _today(timezone_name)
    week_start, week_end = _period_bounds("weekly", today)
    month_start, month_end = _period_bounds("monthly", today)
    active_tasks = [task for task in tasks if task.get("status") in ACTIVE_STATUSES]
    completed_tasks = [task for task in tasks if task.get("status") == "completed"]
    overdue_tasks = [
        task
        for task in active_tasks
        if (due_date := _record_date(task.get("due_date"))) is not None
        and due_date < today
    ]
    completed_week = _completed_in_period(tasks, week_start, week_end, timezone_name)
    completed_month = _completed_in_period(tasks, month_start, month_end, timezone_name)
    rate_base = len(active_tasks) + len(completed_tasks)
    completion_rate = round(len(completed_tasks) / rate_base * 100) if rate_base else None
    upcoming_tasks = [
        task
        for task in active_tasks
        if (due_date := _record_date(task.get("due_date"))) is not None
        and today <= due_date <= today + timedelta(days=7)
    ]
    duration_tracking = _duration_tracking(tasks)
    meeting_workload = _meeting_workload(meetings, today)
    weekly_achievements = [
        {
            "title": str(task.get("title", "")),
            "completed_at": task.get("completed_at"),
            "priority": task.get("priority"),
        }
        for task in sorted(
            completed_week,
            key=lambda task: str(task.get("completed_at", "")),
            reverse=True,
        )[:10]
    ]
    monthly_achievements = [
        {
            "title": str(task.get("title", "")),
            "completed_at": task.get("completed_at"),
            "priority": task.get("priority"),
        }
        for task in sorted(
            completed_month,
            key=lambda task: str(task.get("completed_at", "")),
            reverse=True,
        )[:10]
    ]
    tracked_estimate_minutes = sum(
        int(task.get("estimated_duration_minutes") or 0)
        for task in active_tasks
    )
    return {
        "current_date": today.isoformat(),
        "task_counts": {
            "total": len(tasks),
            "completed": len(completed_tasks),
            "pending": len(active_tasks),
            "overdue": len(overdue_tasks),
            "high_priority": sum(
                task.get("priority") in {"critical", "high"} for task in active_tasks
            ),
            "cancelled": sum(task.get("status") == "cancelled" for task in tasks),
        },
        "completion_rate": completion_rate,
        "achievements": {
            "completed_this_week": len(completed_week),
            "completed_this_month": len(completed_month),
            "weekly": weekly_achievements,
            "monthly": monthly_achievements,
        },
        "duration_tracking": duration_tracking,
        "workload": {
            "active_tasks": len(active_tasks),
            "overdue_tasks": len(overdue_tasks),
            "due_next_seven_days": len(upcoming_tasks),
            "estimated_minutes_in_active_tasks": tracked_estimate_minutes,
            "estimated_hours_in_active_tasks": round(tracked_estimate_minutes / 60, 1),
            **meeting_workload,
        },
        "goals": [
            _goal_progress(goal, tasks, today, timezone_name)
            for goal in sorted(
                goals,
                key=lambda goal: (goal.get("created_at", ""), goal.get("title", "")),
            )
        ],
        "source_note": (
            "Work indicators are calculated from current session records. "
            "They are personal tracking aids, not scientific or psychological assessments."
        ),
    }


def productivity_trend(period: GoalPeriod, count: int) -> dict[str, Any]:
    tasks, _, _, timezone_name = _snapshot()
    today = _today(timezone_name)
    periods = []
    for start, end in _periods(period, count, today):
        completed = _completed_in_period(tasks, start, end, timezone_name)
        actual_minutes = sum(
            int(task.get("actual_duration_minutes") or 0) for task in completed
        )
        periods.append(
            {
                "label": (
                    start.strftime("%b %d")
                    if period == "weekly"
                    else start.strftime("%b %Y")
                ),
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "completed_tasks": len(completed),
                "tracked_minutes": actual_minutes,
            }
        )
    return {"period": period, "periods": periods}


def productivity_insight_context() -> dict[str, Any]:
    summary = productivity_summary()
    facts = []
    if summary["task_counts"]["total"]:
        facts.extend(
            [
                f"{summary['task_counts']['completed']} tasks are completed in the current session.",
                f"{summary['task_counts']['pending']} tasks are active in the current session.",
                f"{summary['task_counts']['overdue']} active tasks are overdue.",
                f"{summary['task_counts']['high_priority']} active tasks have critical or high priority.",
                f"{summary['achievements']['completed_this_week']} tasks were completed this week.",
                f"{summary['achievements']['completed_this_month']} tasks were completed this month.",
            ]
        )
    else:
        facts.append("No task or time-tracking activity has been recorded in this session.")
    duration = summary["duration_tracking"]
    if duration["sample_count"]:
        facts.append(
            f"For {duration['sample_count']} task(s) with both values recorded, "
            f"average estimated time is {duration['average_estimated_minutes']} minutes "
            f"and average actual time is {duration['average_actual_minutes']} minutes."
        )
    goals = []
    for goal in summary["goals"][:10]:
        if "metric" in goal:
            goals.append({key: goal[key] for key in (
                "period", "metric", "current_value", "target_value", "remaining_value"
            )})
            facts.append(
                f"The {goal['period']} goal for {GOAL_METRIC_LABELS[goal['metric']].lower()} "
                f"is at {goal['current_value']} of {goal['target_value']}."
            )
        else:
            goals.append({key: goal[key] for key in (
                "target_date", "priority", "category", "status"
            )})
            facts.append(
                f"A goal has status {goal['status']}, priority {goal['priority']}, "
                f"category {goal['category']}, and target date {goal['target_date']}."
            )
    for day in summary["workload"]["meeting_counts_by_day"]:
        facts.append(
            f"{day['meeting_count']} scheduled meeting(s) are recorded for {day['date']}."
        )
    if summary["workload"]["meeting_minutes_next_seven_days"]:
        facts.append(
            f"{summary['workload']['meeting_minutes_next_seven_days']} scheduled meeting "
            "minutes are recorded in the next seven days."
        )
    return {
        "evidence_facts": facts,
        "task_counts": summary["task_counts"],
        "completion_rate": summary["completion_rate"],
        "achievements": {
            "completed_this_week": summary["achievements"]["completed_this_week"],
            "completed_this_month": summary["achievements"]["completed_this_month"],
        },
        "duration_tracking": duration,
        "workload": summary["workload"],
        "goals": goals,
    }
