from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.services.task_conflict_service import task_schedule_warnings
from app.state import get_state

ACTIVE_TASK_STATUSES = {"not_started", "in_progress", "on_hold"}
INACTIVE_STATUSES = {"cancelled", "completed", "rejected", "declined"}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MAX_CSV_ROWS = 500
MAX_CSV_BYTES = 1_000_000


class CalendarError(Exception):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


class CalendarEventInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)
    date: date
    end_date: date | None = None
    start_time: str = Field(default="", pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$")
    end_time: str = Field(default="", pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$")
    location: str = Field(default="", max_length=200)
    event_type: Literal["appointment", "focus_time", "other"] = "appointment"

    @model_validator(mode="after")
    def validate_event_period(self) -> CalendarEventInput:
        final_date = self.end_date or self.date
        if final_date < self.date:
            raise ValueError("The end date must not precede the start date.")
        if (final_date - self.date).days > 365:
            raise ValueError("An event may not span more than one year.")
        if bool(self.start_time) != bool(self.end_time):
            raise ValueError("Enter both the start and end time, or leave both blank.")
        if self.start_time and self.start_time >= self.end_time:
            raise ValueError("The end time must be after the start time.")
        if final_date != self.date and self.start_time:
            raise ValueError("Multi-day events must be entered as all-day events.")
        return self


class LeaveInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    leave_type: Literal["annual_leave", "other_day_off"]
    start_date: date
    end_date: date
    description: str = Field(min_length=1, max_length=500)
    status: Literal["planned", "approved"] = "planned"

    @model_validator(mode="after")
    def validate_leave_period(self) -> LeaveInput:
        if self.end_date < self.start_date:
            raise ValueError("The leave end date must not precede its start date.")
        if (self.end_date - self.start_date).days > 365:
            raise ValueError("A leave record may not span more than one year.")
        return self


class PublicHolidayInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=160)
    date: date
    end_date: date | None = None
    country: str = Field(min_length=1, max_length=100)
    region: str = Field(default="", max_length=100)
    source: str = Field(min_length=1, max_length=250)

    @field_validator("end_date", mode="before")
    @classmethod
    def parse_optional_end_date(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def validate_holiday_period(self) -> PublicHolidayInput:
        if self.end_date and self.end_date < self.date:
            raise ValueError("The end date must not precede the start date.")
        if self.end_date and (self.end_date - self.date).days > 365:
            raise ValueError("A holiday may not span more than one year.")
        return self

    @field_validator("name", "country", "source")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        if not value:
            raise ValueError("This field must not be blank.")
        return value


def _copy_records(records: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [dict(record) for record in records.values()]


def _parse_date(value: object, record_name: str) -> date:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError) as error:
        raise CalendarError(
            "calendar_data_invalid",
            f"A recorded {record_name} has an invalid date and must be corrected.",
            409,
        ) from error


def _optional_date(value: object, record_name: str) -> date | None:
    if value in (None, ""):
        return None
    return _parse_date(value, record_name)


def _is_active(record: dict[str, Any]) -> bool:
    return str(record.get("status", "")).casefold() not in INACTIVE_STATUSES


def _holiday_applies(
    holiday: dict[str, Any],
    profile: dict[str, Any],
) -> bool:
    country = str(profile.get("country", "")).strip().casefold()
    holiday_country = str(holiday.get("country", "")).strip().casefold()
    if holiday_country and country and holiday_country != country:
        return False
    if holiday_country and not country:
        return False
    region = str(profile.get("region", "")).strip().casefold()
    holiday_region = str(holiday.get("region", "")).strip().casefold()
    return not holiday_region or not region or holiday_region == region


def holidays_for_profile(
    holidays: list[dict[str, Any]],
    profile: dict[str, Any],
) -> list[dict[str, Any]]:
    return [holiday for holiday in holidays if _holiday_applies(holiday, profile)]


def holiday_period(holiday: dict[str, Any]) -> tuple[date, date]:
    start = _parse_date(holiday.get("date"), "public holiday")
    end = _parse_date(holiday.get("end_date") or holiday.get("date"), "public holiday")
    if end < start or (end - start).days > 365:
        raise CalendarError(
            "calendar_data_invalid",
            "A recorded public holiday has an invalid date range and must be corrected.",
            409,
        )
    return start, end


def _working_days_between(
    start: date,
    end: date,
    profile: dict[str, Any],
    holidays: list[dict[str, Any]],
) -> int | None:
    working_days = set(profile.get("working_days", []))
    if not working_days:
        return None
    periods = [holiday_period(holiday) for holiday in holidays_for_profile(holidays, profile)]
    count = 0
    current = start
    while current <= end:
        if WEEKDAYS[current.weekday()] in working_days and not any(
            holiday_start <= current <= holiday_end
            for holiday_start, holiday_end in periods
        ):
            count += 1
        current += timedelta(days=1)
    return count


def _record_conflicts(
    start: date,
    end: date,
    *,
    excluded_leave_id: str | None = None,
) -> list[dict[str, str]]:
    state = get_state()
    with state.lock:
        tasks = [dict(task) for task in state.tasks.values()]
        meetings = [dict(meeting) for meeting in state.meetings.values()]
        events = [dict(event) for event in state.calendar_events.values()]
        leaves = [
            (leave_id, dict(leave))
            for leave_id, leave in state.leave_records.items()
        ]

    conflicts: list[dict[str, str]] = []
    for task in tasks:
        due_date = _optional_date(task.get("due_date"), "task")
        if (
            due_date is not None
            and start <= due_date <= end
            and task.get("priority") == "critical"
            and task.get("status") in ACTIVE_TASK_STATUSES
        ):
            conflicts.append(
                {
                    "type": "critical_deadline",
                    "date": due_date.isoformat(),
                    "title": str(task.get("title", "Critical task deadline")),
                }
            )

    for meeting in meetings:
        if not _is_active(meeting):
            continue
        meeting_date = _optional_date(meeting.get("date"), "meeting")
        if meeting_date is not None and start <= meeting_date <= end:
            conflicts.append(
                {
                    "type": "meeting",
                    "date": meeting_date.isoformat(),
                    "title": str(meeting.get("title", "Scheduled meeting")),
                }
            )

    for event in events:
        if not _is_active(event):
            continue
        event_start = _optional_date(event.get("date"), "calendar event")
        if event_start is None:
            continue
        event_end = _optional_date(event.get("end_date"), "calendar event") or event_start
        if event_start <= end and event_end >= start:
            conflicts.append(
                {
                    "type": "calendar_event",
                    "date": max(start, event_start).isoformat(),
                    "title": str(event.get("title", "Calendar event")),
                }
            )

    for leave_id, leave in leaves:
        if leave_id == excluded_leave_id or not _is_active(leave):
            continue
        leave_start = _parse_date(leave.get("start_date"), "leave record")
        leave_end = _parse_date(
            leave.get("end_date") or leave.get("start_date"),
            "leave record",
        )
        if leave_start <= end and leave_end >= start:
            conflicts.append(
                {
                    "type": "overlapping_leave",
                    "date": max(start, leave_start).isoformat(),
                    "title": str(leave.get("description", "Existing leave")),
                }
            )
    return sorted(conflicts, key=lambda item: (item["date"], item["type"], item["title"]))


def detect_leave_conflicts(
    start: date,
    end: date,
    *,
    excluded_leave_id: str | None = None,
) -> list[dict[str, str]]:
    return _record_conflicts(start, end, excluded_leave_id=excluded_leave_id)


def _balance_for_year(
    year: int,
    profile: dict[str, Any],
    leave_records: list[dict[str, Any]],
    holidays: list[dict[str, Any]],
) -> dict[str, Any]:
    entitlement = profile.get("annual_leave_entitlement_days")
    work_start = date(year, 1, 1)
    work_end = date(year, 12, 31)
    reserved = 0
    can_count = bool(profile.get("working_days"))
    if can_count:
        for leave in leave_records:
            if (
                leave.get("leave_type") != "annual_leave"
                or leave.get("status") == "cancelled"
            ):
                continue
            leave_start = _parse_date(leave.get("start_date"), "leave record")
            leave_end = _parse_date(
                leave.get("end_date") or leave.get("start_date"),
                "leave record",
            )
            overlap_start = max(work_start, leave_start)
            overlap_end = min(work_end, leave_end)
            if overlap_start <= overlap_end:
                reserved += _working_days_between(
                    overlap_start,
                    overlap_end,
                    profile,
                    holidays,
                ) or 0
    return {
        "year": year,
        "entitlement_days": entitlement,
        "reserved_days": reserved if can_count else None,
        "remaining_days": entitlement - reserved if entitlement is not None and can_count else None,
        "status": (
            "configured"
            if entitlement is not None and can_count
            else "working_days_required"
            if not can_count
            else "entitlement_not_set"
        ),
    }


def _bridge_suggestions(
    year: int,
    profile: dict[str, Any],
    holidays: list[dict[str, Any]],
    leave_records: list[dict[str, Any]],
) -> list[dict[str, str]]:
    working_days = set(profile.get("working_days", []))
    if not working_days:
        return []
    applicable_holidays = holidays_for_profile(holidays, profile)
    parsed_holidays = [(holiday, *holiday_period(holiday)) for holiday in applicable_holidays]
    suggestions: dict[date, dict[str, str]] = {}
    for holiday, holiday_start, holiday_end in parsed_holidays:
        candidates = []
        if holiday_start > date.min:
            candidates.append(holiday_start - timedelta(days=1))
        if holiday_end < date.max:
            candidates.append(holiday_end + timedelta(days=1))
        for candidate in candidates:
            if (
                candidate.year != year
                or WEEKDAYS[candidate.weekday()] not in working_days
                or any(start <= candidate <= end for _, start, end in parsed_holidays)
            ):
                continue
            if any(
                leave.get("status") != "cancelled"
                and _parse_date(leave.get("start_date"), "leave record")
                <= candidate
                <= _parse_date(leave.get("end_date"), "leave record")
                for leave in leave_records
            ):
                continue
            if _record_conflicts(candidate, candidate):
                continue
            suggestions[candidate] = {
                "date": candidate.isoformat(),
                "holiday": str(holiday.get("name", "")),
                "source": str(holiday.get("source", "")),
                "reason": (
                    f"Consider taking this workday next to {holiday.get('name', 'the holiday')} "
                    "to extend your time away."
                ),
            }
    return [suggestions[key] for key in sorted(suggestions)][:30]


def _identity(record: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(record.get("name", "")).casefold(),
        str(record.get("country", "")).casefold(),
        str(record.get("region", "")).casefold(),
    )


def _ensure_unique_holiday(
    record: dict[str, Any],
    existing: dict[str, dict[str, Any]],
    excluded_id: str | None = None,
) -> None:
    identity = _identity(record)
    start, end = holiday_period(record)
    if any(
        holiday_id != excluded_id
        and _identity(holiday) == identity
        and start <= holiday_period(holiday)[1]
        and holiday_period(holiday)[0] <= end
        for holiday_id, holiday in existing.items()
    ):
        raise CalendarError(
            "duplicate_holiday",
            "A holiday with the same name, country, and region overlaps these dates.",
            409,
        )


def create_calendar_event(payload: object) -> dict[str, Any]:
    event = CalendarEventInput.model_validate(payload).model_dump(mode="json")
    event.update({"id": str(uuid4()), "status": "scheduled", "source": "user"})
    state = get_state()
    with state.lock:
        state.calendar_events[event["id"]] = event
    return dict(event)


def update_calendar_event(event_id: str, payload: object) -> dict[str, Any] | None:
    event = CalendarEventInput.model_validate(payload).model_dump(mode="json")
    state = get_state()
    with state.lock:
        if event_id not in state.calendar_events:
            return None
        event.update({"id": event_id, "status": "scheduled", "source": "user"})
        state.calendar_events[event_id] = event
    return dict(event)


def delete_calendar_event(event_id: str) -> bool:
    state = get_state()
    with state.lock:
        return state.calendar_events.pop(event_id, None) is not None


def _leave_schedule_conflicts(leave: LeaveInput) -> list[dict[str, str]]:
    return task_schedule_warnings({
        "status": "not_started",
        "start_date": leave.start_date.isoformat(),
        "due_date": leave.end_date.isoformat(),
    })


def preview_leave_schedule_conflicts(payload: object) -> list[dict[str, str]]:
    return _leave_schedule_conflicts(LeaveInput.model_validate(payload))


def create_leave(payload: object) -> dict[str, Any]:
    leave_input = LeaveInput.model_validate(payload)
    leave = leave_input.model_dump(mode="json")
    leave["id"] = str(uuid4())
    state = get_state()
    with state.lock:
        schedule_warnings = _leave_schedule_conflicts(leave_input)
        conflicts = _record_conflicts(
            date.fromisoformat(leave["start_date"]),
            date.fromisoformat(leave["end_date"]),
            excluded_leave_id=leave["id"],
        )
        state.leave_records[leave["id"]] = leave
    return {
        "leave": dict(leave),
        "conflicts": conflicts,
        "schedule_warnings": schedule_warnings,
    }


def update_leave(leave_id: str, payload: object) -> dict[str, Any] | None:
    leave_input = LeaveInput.model_validate(payload)
    leave = leave_input.model_dump(mode="json")
    state = get_state()
    with state.lock:
        if leave_id not in state.leave_records:
            return None
        leave["id"] = leave_id
        schedule_warnings = _leave_schedule_conflicts(leave_input)
        conflicts = _record_conflicts(
            date.fromisoformat(leave["start_date"]),
            date.fromisoformat(leave["end_date"]),
            excluded_leave_id=leave_id,
        )
        state.leave_records[leave_id] = leave
    return {
        "leave": dict(leave),
        "conflicts": conflicts,
        "schedule_warnings": schedule_warnings,
    }


def delete_leave(leave_id: str) -> bool:
    state = get_state()
    with state.lock:
        return state.leave_records.pop(leave_id, None) is not None


def create_public_holiday(payload: object) -> dict[str, Any]:
    holiday = PublicHolidayInput.model_validate(payload).model_dump(mode="json")
    record = {
        **holiday,
        "id": str(uuid4()),
        "year": date.fromisoformat(holiday["date"]).year,
        "source_type": "user_provided",
        "verification": "User-provided; not independently verified.",
    }
    state = get_state()
    with state.lock:
        _ensure_unique_holiday(record, state.public_holidays)
        state.public_holidays[record["id"]] = record
    return dict(record)


def update_public_holiday(holiday_id: str, payload: object) -> dict[str, Any] | None:
    holiday = PublicHolidayInput.model_validate(payload).model_dump(mode="json")
    record = {
        **holiday,
        "id": holiday_id,
        "year": date.fromisoformat(holiday["date"]).year,
        "source_type": "user_provided",
        "verification": "User-provided; not independently verified.",
    }
    state = get_state()
    with state.lock:
        if holiday_id not in state.public_holidays:
            return None
        _ensure_unique_holiday(record, state.public_holidays, excluded_id=holiday_id)
        state.public_holidays[holiday_id] = record
    return dict(record)


def delete_public_holiday(holiday_id: str) -> bool:
    state = get_state()
    with state.lock:
        return state.public_holidays.pop(holiday_id, None) is not None


def import_public_holidays(file_bytes: bytes) -> list[dict[str, Any]]:
    if not file_bytes or len(file_bytes) > MAX_CSV_BYTES:
        raise CalendarError(
            "invalid_holiday_file",
            "Choose a non-empty CSV file no larger than 1 MB.",
        )
    try:
        text = file_bytes.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        headers = [header.strip().casefold() for header in (reader.fieldnames or [])]
        required = {"date", "name", "country", "region", "source"}
        if len(headers) != len(set(headers)) or not required.issubset(headers):
            raise CalendarError(
                "invalid_holiday_file",
                "The CSV needs date, name, country, region, and source columns.",
            )
        reader.fieldnames = headers
        rows = list(reader)
    except UnicodeDecodeError as error:
        raise CalendarError(
            "invalid_holiday_file",
            "The CSV must use UTF-8 text encoding.",
        ) from error
    except csv.Error as error:
        raise CalendarError(
            "invalid_holiday_file",
            "The CSV file could not be read.",
        ) from error

    if not rows or len(rows) > MAX_CSV_ROWS:
        raise CalendarError(
            "invalid_holiday_file",
            "The CSV must contain between 1 and 500 holiday rows.",
        )

    parsed: list[dict[str, Any]] = []
    try:
        for index, row in enumerate(rows, start=2):
            if None in row or not all(
                str(row.get(key) or "").strip()
                for key in ("date", "name", "country", "source")
            ):
                raise CalendarError(
                    "invalid_holiday_file",
                    f"Check the CSV fields on row {index}.",
                )
            parsed.append(
                PublicHolidayInput.model_validate(
                    {
                        "date": row["date"],
                        "end_date": row.get("end_date") or None,
                        "name": row["name"],
                        "country": row["country"],
                        "region": row.get("region", ""),
                        "source": row["source"],
                    }
                ).model_dump(mode="json")
            )
    except ValidationError as error:
        raise CalendarError(
            "invalid_holiday_file",
            "One or more holiday rows contain invalid information.",
        ) from error

    records = [
        {
            **holiday,
            "id": str(uuid4()),
            "year": date.fromisoformat(holiday["date"]).year,
            "source_type": "user_provided",
            "verification": "User-provided; not independently verified.",
        }
        for holiday in parsed
    ]
    checked: dict[str, dict[str, Any]] = {}
    for record in records:
        _ensure_unique_holiday(record, checked)
        checked[record["id"]] = record

    state = get_state()
    with state.lock:
        for record in records:
            _ensure_unique_holiday(record, state.public_holidays)
        state.public_holidays.update({record["id"]: record for record in records})
    return [dict(record) for record in records]


def list_public_holidays(
    *,
    year: int | None = None,
    country: str = "",
    region: str = "",
) -> list[dict[str, Any]]:
    state = get_state()
    with state.lock:
        holidays = _copy_records(state.public_holidays)
    if country:
        holidays = [
            holiday
            for holiday in holidays
            if str(holiday.get("country", "")).casefold() == country.casefold()
        ]
    if region:
        holidays = [
            holiday
            for holiday in holidays
            if not holiday.get("region")
            or str(holiday.get("region", "")).casefold() == region.casefold()
        ]
    if year is not None:
        holidays = [
            holiday
            for holiday in holidays
            if holiday_period(holiday)[0].year <= year <= holiday_period(holiday)[1].year
        ]
    holidays.sort(key=lambda holiday: (str(holiday.get("date", "")), str(holiday.get("name", ""))))
    return holidays


def _event_record(
    *,
    record_id: str,
    title: object,
    start_date: date,
    end_date: date | None = None,
    source: str,
    kind: str,
    start_time: object = "",
    end_time: object = "",
    status: object = "",
    description: object = "",
    editable: bool = False,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    event = {
        "id": record_id,
        "title": str(title or "Untitled"),
        "date": start_date.isoformat(),
        "end_date": (end_date or start_date).isoformat(),
        "start_time": str(start_time or ""),
        "end_time": str(end_time or ""),
        "source": source,
        "kind": kind,
        "status": str(status or ""),
        "description": str(description or ""),
        "editable": editable,
    }
    if extra:
        event.update(extra)
    return event


def _calendar_events(
    start: date,
    end: date,
    profile: dict[str, Any],
) -> list[dict[str, Any]]:
    state = get_state()
    with state.lock:
        tasks = {key: dict(value) for key, value in state.tasks.items()}
        planner_entries = {key: dict(value) for key, value in state.planner_entries.items()}
        meetings = {key: dict(value) for key, value in state.meetings.items()}
        events = {key: dict(value) for key, value in state.calendar_events.items()}
        leaves = {key: dict(value) for key, value in state.leave_records.items()}
        holidays = {key: dict(value) for key, value in state.public_holidays.items()}

    combined: list[dict[str, Any]] = []

    def add(
        record_id: str,
        record: dict[str, Any],
        date_key: str,
        source: str,
        kind: str,
        *,
        end_key: str | None = None,
        editable: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> None:
        if not _is_active(record):
            return
        event_start = _optional_date(record.get(date_key), source)
        if event_start is None:
            return
        event_end = (
            _optional_date(record.get(end_key), source) if end_key else None
        ) or event_start
        if event_start > end or event_end < start:
            return
        combined.append(
            _event_record(
                record_id=record_id,
                title=record.get("title") or record.get("name") or record.get("description"),
                start_date=event_start,
                end_date=event_end,
                source=source,
                kind=kind,
                start_time=record.get("start_time"),
                end_time=record.get("end_time"),
                status=record.get("status"),
                description=record.get("description"),
                editable=editable,
                extra=extra,
            )
        )

    for task_id, task in tasks.items():
        due_date = _optional_date(task.get("due_date"), "task deadline")
        scheduled_date = (
            _optional_date(task.get("start_date") or task.get("due_date"), "task")
            if task.get("start_time") and task.get("end_time")
            else due_date
        )
        if scheduled_date is not None and start <= scheduled_date <= end:
            add(
                f"task:{task_id}",
                {
                    **task,
                    "title": task.get("title"),
                    "date": scheduled_date.isoformat(),
                },
                "date",
                "task",
                "task_scheduled" if task.get("start_time") else "task_deadline",
                extra={
                    "task_id": task_id,
                    "priority": task.get("priority", ""),
                    "task_status": task.get("status", ""),
                },
            )

    for entry_id, entry in planner_entries.items():
        add(f"planner:{entry_id}", entry, "date", "planner", "schedule")
    for meeting_id, meeting in meetings.items():
        add(f"meeting:{meeting_id}", meeting, "date", "meeting", "meeting")
    for event_id, event in events.items():
        add(
            f"calendar:{event_id}",
            event,
            "date",
            "calendar",
            str(event.get("event_type", "appointment")),
            end_key="end_date",
            editable=True,
            extra={"record_id": event_id, "location": event.get("location", "")},
        )
    for leave_id, leave in leaves.items():
        add(
            f"leave:{leave_id}",
            {
                **leave,
                "title": leave.get("description"),
                "date": leave.get("start_date"),
                "end_date": leave.get("end_date"),
            },
            "date",
            "leave",
            str(leave.get("leave_type", "other_day_off")),
            end_key="end_date",
            editable=True,
            extra={"record_id": leave_id, "leave_type": leave.get("leave_type")},
        )
    for holiday_id, holiday in holidays.items():
        if _holiday_applies(holiday, profile):
            add(
                f"holiday:{holiday_id}",
                {**holiday, "title": holiday.get("name")},
                "date",
                "public_holiday",
                "public_holiday",
                end_key="end_date",
                extra={
                    "record_id": holiday_id,
                    "country": holiday.get("country", ""),
                    "region": holiday.get("region", ""),
                    "source_detail": holiday.get("source", ""),
                    "verification": holiday.get("verification", "User-provided; not independently verified."),
                },
            )
    combined.sort(
        key=lambda event: (
            event["date"],
            event["start_time"],
            event["end_date"],
            event["title"].casefold(),
        )
    )
    return combined


def get_calendar_overview(
    start: date,
    end: date,
    *,
    year: int | None = None,
) -> dict[str, Any]:
    if end < start or (end - start).days > 62:
        raise CalendarError(
            "invalid_date_range",
            "Choose a valid calendar range of no more than 63 days.",
        )
    state = get_state()
    with state.lock:
        profile = dict(state.profile)
        leave_records = _copy_records(state.leave_records)
        holidays = _copy_records(state.public_holidays)
        meetings = _copy_records(state.meetings)
    balance_year = year or start.year
    leaves = []
    for leave in leave_records:
        if leave.get("status") == "cancelled":
            continue
        leave_start = _parse_date(leave.get("start_date"), "leave record")
        leave_end = _parse_date(
            leave.get("end_date") or leave.get("start_date"),
            "leave record",
        )
        if leave_start <= end and leave_end >= start:
            leaves.append(
                {
                    **leave,
                    "conflicts": _record_conflicts(
                        leave_start,
                        leave_end,
                        excluded_leave_id=str(leave.get("id", "")),
                    ),
                    "days_counted": _working_days_between(
                        leave_start,
                        leave_end,
                        profile,
                        holidays,
                    ),
                }
            )
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "events": _calendar_events(start, end, profile),
        "leave_records": leaves,
        "leave_balance": _balance_for_year(
            balance_year,
            profile,
            leave_records,
            holidays,
        ),
        "bridge_suggestions": _bridge_suggestions(
            balance_year,
            profile,
            holidays,
            leave_records,
        ),
    }
