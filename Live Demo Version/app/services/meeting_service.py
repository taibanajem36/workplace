from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.task_service import create_task
from app.state import get_state

MeetingStatus = Literal["scheduled", "completed", "cancelled", "rescheduled"]
TIME_PATTERN = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")


class MeetingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=160)
    date: date
    start_time: str
    end_time: str
    location: str = Field(default="", max_length=300)
    participants: list[str] = Field(default_factory=list, max_length=30)
    description: str = Field(default="", max_length=2000)
    agenda: str = Field(default="", max_length=4000)
    preparation_notes: str = Field(default="", max_length=4000)
    related_task_ids: list[str] = Field(default_factory=list, max_length=20)
    follow_up_actions: list[str] = Field(default_factory=list, max_length=20)
    status: MeetingStatus = "scheduled"

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_time(cls, value: str) -> str:
        if not TIME_PATTERN.fullmatch(value):
            raise ValueError("Use a valid 24-hour time such as 09:30.")
        return value

    @field_validator("participants", "related_task_ids", "follow_up_actions")
    @classmethod
    def clean_lists(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values if value.strip()]
        if len(cleaned) != len({value.casefold() for value in cleaned}):
            raise ValueError("List entries must be unique.")
        if any(len(value) > 160 for value in cleaned):
            raise ValueError("List entries may not exceed 160 characters.")
        return cleaned

    @model_validator(mode="after")
    def validate_meeting_period(self) -> MeetingInput:
        if self.end_time <= self.start_time:
            raise ValueError("The meeting end time must be after its start time.")
        return self


class MeetingError(ValueError):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _copy_meeting(meeting: dict[str, Any]) -> dict[str, Any]:
    return {
        **meeting,
        "participants": list(meeting.get("participants", [])),
        "related_task_ids": list(meeting.get("related_task_ids", [])),
        "follow_up_actions": [
            dict(action) for action in meeting.get("follow_up_actions", [])
        ],
    }


def _follow_up_records(
    titles: list[str],
    existing: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    existing_actions = existing or []
    previous = {
        str(action.get("title", "")).casefold(): action for action in existing_actions
    }
    actions = []
    for title in titles:
        prior = previous.get(title.casefold())
        actions.append(
            {
                "id": str(prior.get("id")) if prior else str(uuid4()),
                "title": title,
                "task_id": prior.get("task_id") if prior else None,
            }
        )
    included_titles = {action["title"].casefold() for action in actions}
    actions.extend(
        dict(action)
        for action in existing_actions
        if action.get("task_id")
        and str(action.get("title", "")).casefold() not in included_titles
    )
    return actions


def _validate_task_links(task_ids: list[str], tasks: dict[str, dict[str, Any]]) -> None:
    if any(task_id not in tasks for task_id in task_ids):
        raise MeetingError(
            "invalid_task_link",
            "Choose existing tasks when linking this meeting.",
        )


def _minutes(value: object) -> int | None:
    if not isinstance(value, str) or not TIME_PATTERN.fullmatch(value):
        return None
    hour, minute = value.split(":")
    return int(hour) * 60 + int(minute)


def _date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _time_overlaps(
    start_time: str,
    end_time: str,
    record_start: object,
    record_end: object,
) -> bool:
    if not record_start and not record_end:
        return True
    other_start = _minutes(record_start)
    other_end = _minutes(record_end)
    if other_start is None or other_end is None:
        return True
    start = _minutes(start_time)
    end = _minutes(end_time)
    return start is not None and end is not None and start < other_end and other_start < end


def _active(record: dict[str, Any]) -> bool:
    return str(record.get("status", "scheduled")).casefold() not in {
        "cancelled",
        "completed",
        "rejected",
    }


def _conflict(
    kind: str,
    record: dict[str, Any],
    meeting_date: date,
    start_time: str,
    end_time: str,
) -> dict[str, str] | None:
    if not _active(record):
        return None
    record_start = _date(record.get("date") or record.get("scheduled_date"))
    record_end = _date(record.get("end_date")) or record_start
    if record_start is None or record_end is None or not record_start <= meeting_date <= record_end:
        return None
    if not _time_overlaps(
        start_time,
        end_time,
        record.get("start_time"),
        record.get("end_time"),
    ):
        return None
    return {
        "type": kind,
        "date": meeting_date.isoformat(),
        "title": str(record.get("title") or "Scheduled commitment")[:160],
    }


def _meeting_conflicts(
    meeting_date: date,
    start_time: str,
    end_time: str,
    *,
    excluded_meeting_id: str | None = None,
) -> list[dict[str, str]]:
    state = get_state()
    conflicts: list[dict[str, str]] = []
    for meeting_id, meeting in state.meetings.items():
        if meeting_id == excluded_meeting_id:
            continue
        conflict = _conflict("meeting", meeting, meeting_date, start_time, end_time)
        if conflict:
            conflicts.append(conflict)
    for event in state.calendar_events.values():
        conflict = _conflict(
            "calendar_event", event, meeting_date, start_time, end_time
        )
        if conflict:
            conflicts.append(conflict)
    for entry in state.planner_entries.values():
        conflict = _conflict("planner_block", entry, meeting_date, start_time, end_time)
        if conflict:
            conflicts.append(conflict)
    return sorted(
        conflicts,
        key=lambda item: (item["date"], item["type"], item["title"].casefold()),
    )


def list_meetings(
    *,
    search: str = "",
    status: str = "",
) -> list[dict[str, Any]]:
    state = get_state()
    with state.lock:
        meetings = [_copy_meeting(meeting) for meeting in state.meetings.values()]
        tasks = {task_id: dict(task) for task_id, task in state.tasks.items()}

    term = search.casefold()
    if term:
        meetings = [
            meeting
            for meeting in meetings
            if any(
                term in str(value).casefold()
                for value in (
                    meeting["title"],
                    meeting["description"],
                    meeting["agenda"],
                    meeting["location"],
                    meeting["preparation_notes"],
                    *meeting["participants"],
                )
            )
        ]
    if status:
        meetings = [meeting for meeting in meetings if meeting["status"] == status]
    for meeting in meetings:
        meeting["related_tasks"] = [
            {
                "id": task_id,
                "title": str(tasks[task_id].get("title", "Unavailable task")),
                "status": tasks[task_id].get("status", "unavailable"),
            }
            for task_id in meeting["related_task_ids"]
            if task_id in tasks
        ]
    meetings.sort(
        key=lambda meeting: (
            meeting["date"],
            meeting["start_time"],
            meeting["title"].casefold(),
        )
    )
    return meetings


def create_meeting(payload: object) -> dict[str, Any]:
    validated = MeetingInput.model_validate(payload)
    fields = validated.model_dump(mode="json")
    state = get_state()
    with state.lock:
        _validate_task_links(fields["related_task_ids"], state.tasks)
        now = _now_utc()
        meeting = {
            **fields,
            "id": str(uuid4()),
            "follow_up_actions": _follow_up_records(fields["follow_up_actions"]),
            "created_at": now,
            "updated_at": now,
        }
        conflicts = (
            _meeting_conflicts(
                validated.date,
                validated.start_time,
                validated.end_time,
            )
            if fields["status"] not in {"cancelled", "completed"}
            else []
        )
        state.meetings[meeting["id"]] = meeting
    return {"meeting": _copy_meeting(meeting), "conflicts": conflicts}


def update_meeting(meeting_id: str, payload: object) -> dict[str, Any] | None:
    validated = MeetingInput.model_validate(payload)
    fields = validated.model_dump(mode="json")
    state = get_state()
    with state.lock:
        existing = state.meetings.get(meeting_id)
        if existing is None:
            return None
        _validate_task_links(fields["related_task_ids"], state.tasks)
        meeting = {
            **fields,
            "id": meeting_id,
            "follow_up_actions": _follow_up_records(
                fields["follow_up_actions"],
                existing.get("follow_up_actions", []),
            ),
            "created_at": existing.get("created_at", _now_utc()),
            "updated_at": _now_utc(),
        }
        conflicts = (
            _meeting_conflicts(
                validated.date,
                validated.start_time,
                validated.end_time,
                excluded_meeting_id=meeting_id,
            )
            if fields["status"] not in {"cancelled", "completed"}
            else []
        )
        state.meetings[meeting_id] = meeting
    return {"meeting": _copy_meeting(meeting), "conflicts": conflicts}


def delete_meeting(meeting_id: str) -> bool:
    state = get_state()
    with state.lock:
        return state.meetings.pop(meeting_id, None) is not None


def convert_follow_up_to_task(
    meeting_id: str,
    action_id: str,
) -> dict[str, Any]:
    state = get_state()
    with state.lock:
        meeting = state.meetings.get(meeting_id)
        if meeting is None:
            raise MeetingError("meeting_not_found", "The meeting was not found.", 404)
        action = next(
            (
                item
                for item in meeting.get("follow_up_actions", [])
                if item.get("id") == action_id
            ),
            None,
        )
        if action is None:
            raise MeetingError(
                "follow_up_not_found",
                "The meeting follow-up action was not found.",
                404,
            )
        if action.get("task_id"):
            raise MeetingError(
                "follow_up_already_converted",
                "This follow-up already has a task in the current session.",
                409,
            )
        task = create_task(
            {
                "title": action["title"],
                "description": (
                    f"Follow-up from meeting: {meeting['title']} on {meeting['date']}."
                ),
                "task_type": "meeting_follow_up",
            }
        )
        action["task_id"] = task["id"]
        meeting["updated_at"] = _now_utc()
        return {"task": task, "action": dict(action)}
