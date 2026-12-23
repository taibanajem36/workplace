from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.services.calendar_service import holidays_for_profile
from app.state import get_state

TASK_TERMS = (
    "task",
    "work",
    "deadline",
    "due",
    "priority",
    "urgent",
    "responsibil",
    "مهمة",
    "مهام",
    "عمل",
    "أولوية",
    "موعد",
)
PLANNER_TERMS = (
    "plan",
    "schedule",
    "today",
    "tomorrow",
    "week",
    "calendar",
    "خطة",
    "جدول",
    "اليوم",
    "غدا",
    "الأسبوع",
)
MEETING_TERMS = ("meeting", "agenda", "appointment", "اجتماع", "اجتماعات")
TIME_AWAY_TERMS = (
    "leave",
    "holiday",
    "vacation",
    "day off",
    "إجازة",
    "عطلة",
    "عطل",
)
OPERATIONAL_TERMS = (
    "operational",
    "objective",
    "kpi",
    "deliverable",
    "activity",
    "activities",
    "تشغيلي",
    "هدف",
    "مؤشر",
    "مخرج",
    "نشاط",
)


def _contains_any(question: str, terms: tuple[str, ...]) -> bool:
    return any(term in question for term in terms)


def _truncate(value: object, limit: int) -> str:
    return str(value or "")[:limit]


def build_relevant_context(question: str) -> dict[str, Any]:
    """Return only the current-session records relevant to this request."""
    query = question.casefold()
    include_tasks = _contains_any(query, TASK_TERMS) or _contains_any(
        query, PLANNER_TERMS
    )
    include_planner = _contains_any(query, PLANNER_TERMS)
    include_meetings = _contains_any(query, MEETING_TERMS) or include_planner
    include_time_away = _contains_any(query, TIME_AWAY_TERMS) or include_planner
    include_completed = any(
        term in query for term in ("completed", "finished", "done", "summar", "report")
    )
    today = date.today()
    lookahead = today + timedelta(days=31)

    state = get_state()
    with state.lock:
        profile = dict(state.profile)
        settings = dict(state.settings)
        tasks = [dict(task) for task in state.tasks.values()]
        planner_entries = [
            dict(entry) for entry in state.planner_entries.values()
        ]
        meetings = [dict(meeting) for meeting in state.meetings.values()]
        holidays = [dict(holiday) for holiday in state.public_holidays.values()]
        leave_records = [dict(record) for record in state.leave_records.values()]
        calendar_events = [dict(event) for event in state.calendar_events.values()]
        operational_activities = [
            dict(activity) for activity in state.operational_activities.values()
        ]

    linked_activity_ids = {
        str(task.get("operational_activity_id"))
        for task in tasks
        if task.get("operational_activity_id")
    }
    include_operational = (
        _contains_any(query, OPERATIONAL_TERMS)
        or include_planner
        or (include_tasks and bool(linked_activity_ids))
    )

    context: dict[str, Any] = {
        "language": profile.get("preferred_language", "en"),
        "work_preferences": {
            "working_days": profile.get("working_days", []),
            "work_start": profile.get("work_start", ""),
            "work_end": profile.get("work_end", ""),
            "timezone": profile.get("timezone", ""),
            "country": profile.get("country", ""),
            "region": profile.get("region", ""),
            "annual_leave_entitlement_days": profile.get(
                "annual_leave_entitlement_days"
            ),
            "productivity_preferences": _truncate(
                settings.get("productivity_preferences", ""), 500
            ),
        },
        "current_date": today.isoformat(),
    }

    if include_tasks:
        task_map = {str(task.get("id")): task for task in tasks}
        task_records = []
        for task in tasks:
            if task.get("status") in {"cancelled"}:
                continue
            if task.get("status") == "completed" and not include_completed:
                continue
            dependencies = [
                {
                    "title": _truncate(task_map.get(dependency, {}).get("title"), 160),
                    "status": task_map.get(dependency, {}).get("status", "unavailable"),
                }
                for dependency in task.get("dependencies", [])
            ]
            task_records.append(
                {
                    "id": task.get("id"),
                    "title": _truncate(task.get("title"), 160),
                    "description": _truncate(task.get("description"), 400),
                    "status": task.get("status"),
                    "priority": task.get("priority"),
                    "task_type": task.get("task_type"),
                    "due_date": task.get("due_date"),
                    "start_date": task.get("start_date"),
                    "start_time": task.get("start_time"),
                    "end_time": task.get("end_time"),
                    "estimated_duration_minutes": task.get(
                        "estimated_duration_minutes"
                    ),
                    "operational_activity_id": task.get(
                        "operational_activity_id"
                    ),
                    "dependencies": dependencies,
                }
            )
        context["tasks"] = task_records[:30]

    if include_planner:
        context["planner_entries"] = [
            {
                "date": entry.get("date"),
                "start_time": entry.get("start_time"),
                "end_time": entry.get("end_time"),
                "title": _truncate(entry.get("title"), 160),
                "kind": entry.get("kind", "task"),
            }
            for entry in planner_entries
            if str(entry.get("date", ""))[:10] <= lookahead.isoformat()
        ][:50]

    if include_meetings:
        context["meetings"] = [
            {
                "title": _truncate(meeting.get("title"), 160),
                "date": meeting.get("date"),
                "start_time": meeting.get("start_time"),
                "end_time": meeting.get("end_time"),
                "status": meeting.get("status"),
                "location": _truncate(meeting.get("location"), 200),
                "participants": [
                    _truncate(participant, 120)
                    for participant in meeting.get("participants", [])[:20]
                ],
                "description": _truncate(meeting.get("description"), 300),
                "agenda": _truncate(meeting.get("agenda"), 500),
                "preparation_notes": _truncate(
                    meeting.get("preparation_notes"), 500
                ),
                "follow_up_actions": [
                    _truncate(action.get("title"), 160)
                    for action in meeting.get("follow_up_actions", [])[:20]
                ],
            }
            for meeting in meetings
            if today.isoformat()
            <= str(meeting.get("date", ""))[:10]
            <= lookahead.isoformat()
            and meeting.get("status") not in {"cancelled", "completed"}
        ][:20]

    if include_time_away:
        context["calendar_events"] = [
            {
                "title": _truncate(event.get("title"), 160),
                "date": event.get("date"),
                "end_date": event.get("end_date"),
                "start_time": event.get("start_time"),
                "end_time": event.get("end_time"),
                "event_type": event.get("event_type"),
            }
            for event in calendar_events
            if today.isoformat()
            <= str(event.get("date", ""))[:10]
            <= lookahead.isoformat()
        ][:20]
        context["public_holidays"] = [
            {
                "title": _truncate(holiday.get("title") or holiday.get("name"), 160),
                "date": holiday.get("date"),
                "end_date": holiday.get("end_date") or holiday.get("date"),
                "source": _truncate(holiday.get("source"), 200),
                "country": _truncate(holiday.get("country"), 100),
                "region": _truncate(holiday.get("region"), 100),
                "verification": holiday.get("verification"),
            }
            for holiday in holidays_for_profile(holidays, profile)
            if str(holiday.get("date", ""))[:10] <= lookahead.isoformat()
            and str(holiday.get("end_date") or holiday.get("date", ""))[:10]
            >= today.isoformat()
        ][:20]
        context["leave_records"] = [
            {
                "title": _truncate(record.get("title") or record.get("description"), 160),
                "start_date": record.get("start_date"),
                "end_date": record.get("end_date"),
                "status": record.get("status"),
                "leave_type": record.get("leave_type"),
                "description": _truncate(record.get("description"), 300),
            }
            for record in leave_records
            if str(record.get("end_date") or record.get("start_date") or "")[:10]
            >= today.isoformat()
        ][:20]

    if include_operational:
        activity_records = []
        for activity in operational_activities:
            activity_id = str(activity.get("id", ""))
            if (
                not _contains_any(query, OPERATIONAL_TERMS)
                and not include_planner
                and activity_id not in linked_activity_ids
            ):
                continue
            linked_tasks = [
                task
                for task in tasks
                if task.get("operational_activity_id") == activity_id
            ]
            progress = (
                round(
                    sum(task.get("status") == "completed" for task in linked_tasks)
                    / len(linked_tasks)
                    * 100
                )
                if activity.get("progress_mode") == "linked_tasks" and linked_tasks
                else activity.get("completion_percent", 0)
            )
            activity_records.append(
                {
                    "activity_code": _truncate(activity.get("activity_code"), 80),
                    "plan_year": activity.get("plan_year"),
                    "title": _truncate(activity.get("title"), 200),
                    "strategic_objective": _truncate(
                        activity.get("strategic_objective"), 300
                    ),
                    "operational_objective": _truncate(
                        activity.get("operational_objective"), 300
                    ),
                    "description": _truncate(activity.get("description"), 400),
                    "responsible_department": _truncate(
                        activity.get("responsible_department"), 200
                    ),
                    "responsibility": _truncate(activity.get("responsibility"), 300),
                    "performance_indicators": [
                        _truncate(value, 200)
                        for value in activity.get("performance_indicators", [])[:20]
                    ],
                    "expected_outputs": [
                        _truncate(value, 200)
                        for value in activity.get("expected_outputs", [])[:20]
                    ],
                    "deliverables": [
                        _truncate(value, 200)
                        for value in activity.get("deliverables", [])[:20]
                    ],
                    "target_date": activity.get("target_date"),
                    "status": activity.get("status"),
                    "progress_mode": activity.get("progress_mode"),
                    "progress_percent": progress,
                    "linked_tasks": [
                        {
                            "title": _truncate(task.get("title"), 160),
                            "status": task.get("status"),
                        }
                        for task in linked_tasks[:20]
                    ],
                    "supporting_information": _truncate(
                        activity.get("supporting_information"), 400
                    ),
                    "source_reference": _truncate(
                        activity.get("source_reference"), 200
                    ),
                    "verification": activity.get("verification"),
                }
            )
        context["operational_activities"] = activity_records[:30]

    return context
