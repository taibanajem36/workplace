from __future__ import annotations

import csv
import io
from datetime import date, timedelta, datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)

from app.state import get_state

ActivityStatus = Literal[
    "not_started",
    "in_progress",
    "on_hold",
    "completed",
    "cancelled",
]
ProgressMode = Literal["manual", "linked_tasks"]
MAX_CSV_BYTES = 1_000_000
MAX_CSV_ROWS = 500
LIST_FIELDS = (
    "performance_indicators",
    "expected_outputs",
    "deliverables",
)
CSV_FIELDS = {
    "activity_code",
    "plan_year",
    "strategic_objective",
    "operational_objective",
    "title",
    "description",
    "responsible_department",
    "responsibility",
    "performance_indicators",
    "expected_outputs",
    "deliverables",
    "target_date",
    "status",
    "completion_percent",
    "progress_mode",
    "supporting_information",
    "source_reference",
}


class OperationalActivityInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    activity_code: str = Field(default="", max_length=80)
    plan_year: int = Field(ge=2000, le=2100)
    strategic_objective: str = Field(default="", max_length=1000)
    operational_objective: str = Field(default="", max_length=1000)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=3000)
    responsible_department: str = Field(default="", max_length=200)
    responsibility: str = Field(default="", max_length=1000)
    performance_indicators: list[str] = Field(default_factory=list, max_length=30)
    expected_outputs: list[str] = Field(default_factory=list, max_length=30)
    deliverables: list[str] = Field(default_factory=list, max_length=30)
    target_date: date | None = None
    status: ActivityStatus = "not_started"
    completion_percent: int = Field(default=0, ge=0, le=100)
    progress_mode: ProgressMode = "manual"
    supporting_information: str = Field(default="", max_length=4000)
    source_reference: str = Field(default="", max_length=300)

    @field_validator("target_date", mode="before")
    @classmethod
    def parse_optional_target_date(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("completion_percent", mode="before")
    @classmethod
    def parse_optional_completion(cls, value: object) -> object:
        return 0 if value == "" else value

    @field_validator(*LIST_FIELDS)
    @classmethod
    def clean_lists(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values if value.strip()]
        if any(len(value) > 500 for value in cleaned):
            raise ValueError("Each list item may not exceed 500 characters.")
        return cleaned


class OperationalPlanError(ValueError):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _copy_activity(activity: dict[str, Any]) -> dict[str, Any]:
    return {
        **activity,
        **{field: list(activity.get(field, [])) for field in LIST_FIELDS},
    }


def _ensure_unique_code(
    activity: dict[str, Any],
    activities: dict[str, dict[str, Any]],
    excluded_id: str | None = None,
) -> None:
    code = str(activity.get("activity_code", "")).casefold()
    if code and any(
        activity_id != excluded_id
        and str(existing.get("activity_code", "")).casefold() == code
        for activity_id, existing in activities.items()
    ):
        raise OperationalPlanError(
            "duplicate_activity_code",
            "An activity with this code already exists in the current session.",
            409,
        )


def _with_task_progress(
    activity: dict[str, Any],
    tasks: list[dict[str, Any]],
) -> dict[str, Any]:
    linked_tasks = [
        task
        for task in tasks
        if task.get("operational_activity_id") == activity["id"]
    ]
    completed = sum(task.get("status") == "completed" for task in linked_tasks)
    if activity["progress_mode"] == "linked_tasks":
        progress = round(completed / len(linked_tasks) * 100) if linked_tasks else 0
        status = activity["status"]
        if status not in {"on_hold", "cancelled"}:
            if linked_tasks and completed == len(linked_tasks):
                status = "completed"
            elif any(task.get("status") in {"completed", "in_progress"} for task in linked_tasks):
                status = "in_progress"
            else:
                status = "not_started"
    else:
        progress = activity["completion_percent"]
        status = activity["status"]
    return {
        **_copy_activity(activity),
        "status": status,
        "progress_percent": progress,
        "linked_task_count": len(linked_tasks),
        "linked_tasks": [
            {
                "id": task["id"],
                "title": str(task.get("title", "")),
                "status": task.get("status", "not_started"),
                "due_date": task.get("due_date"),
                "priority": task.get("priority"),
            }
            for task in linked_tasks
        ],
    }


def _summary(activities: list[dict[str, Any]]) -> dict[str, int]:
    today = date.today()
    cutoff = today + timedelta(days=30)
    return {
        "total": len(activities),
        "completed": sum(activity["status"] == "completed" for activity in activities),
        "due_soon": sum(
            activity["target_date"] is not None
            and today <= date.fromisoformat(activity["target_date"]) <= cutoff
            and activity["status"] not in {"completed", "cancelled"}
            for activity in activities
        ),
        "without_linked_tasks": sum(
            activity["linked_task_count"] == 0
            and activity["status"] not in {"completed", "cancelled"}
            for activity in activities
        ),
    }


def list_activities(
    *,
    year: int | None = None,
    search: str = "",
    status: str = "",
) -> dict[str, Any]:
    state = get_state()
    with state.lock:
        activities = [_copy_activity(item) for item in state.operational_activities.values()]
        tasks = [dict(task) for task in state.tasks.values()]

    term = search.casefold()
    result = []
    for activity in activities:
        if year is not None and activity["plan_year"] != year:
            continue
        searchable = " ".join(
            [
                str(activity.get(key, ""))
                for key in (
                    "activity_code",
                    "title",
                    "description",
                    "strategic_objective",
                    "operational_objective",
                    "responsible_department",
                    "responsibility",
                    "target_date",
                    "supporting_information",
                )
            ]
            + [value for key in LIST_FIELDS for value in activity.get(key, [])]
        ).casefold()
        if term and term not in searchable:
            continue
        current = _with_task_progress(activity, tasks)
        if status and current["status"] != status:
            continue
        result.append(current)

    result.sort(
        key=lambda activity: (
            activity["target_date"] or "9999-12-31",
            activity["title"].casefold(),
        )
    )
    return {"activities": result, "summary": _summary(result)}


def create_activity(payload: object) -> dict[str, Any]:
    fields = OperationalActivityInput.model_validate(payload).model_dump(mode="json")
    activity = {
        **fields,
        "id": str(uuid4()),
        "source_type": "user_provided",
        "verification": "User-provided; not independently verified.",
        "created_at": _now_utc(),
        "updated_at": _now_utc(),
    }
    state = get_state()
    with state.lock:
        _ensure_unique_code(activity, state.operational_activities)
        state.operational_activities[activity["id"]] = activity
        tasks = [dict(task) for task in state.tasks.values()]
    return _with_task_progress(activity, tasks)


def update_activity(
    activity_id: str,
    payload: object,
) -> dict[str, Any] | None:
    fields = OperationalActivityInput.model_validate(payload).model_dump(mode="json")
    state = get_state()
    with state.lock:
        existing = state.operational_activities.get(activity_id)
        if existing is None:
            return None
        activity = {
            **fields,
            "id": activity_id,
            "source_type": existing.get("source_type", "user_provided"),
            "verification": existing.get(
                "verification", "User-provided; not independently verified."
            ),
            "created_at": existing.get("created_at", _now_utc()),
            "updated_at": _now_utc(),
        }
        _ensure_unique_code(
            activity,
            state.operational_activities,
            excluded_id=activity_id,
        )
        state.operational_activities[activity_id] = activity
        tasks = [dict(task) for task in state.tasks.values()]
    return _with_task_progress(activity, tasks)


def delete_activity(activity_id: str) -> bool:
    state = get_state()
    with state.lock:
        if activity_id not in state.operational_activities:
            return False
        linked_tasks = [
            task
            for task in state.tasks.values()
            if task.get("operational_activity_id") == activity_id
        ]
        if linked_tasks:
            raise OperationalPlanError(
                "activity_has_linked_tasks",
                "Unlink this activity from its tasks before deleting it.",
                409,
            )
        del state.operational_activities[activity_id]
        return True


def import_activities(file_bytes: bytes) -> list[dict[str, Any]]:
    if not file_bytes or len(file_bytes) > MAX_CSV_BYTES:
        raise OperationalPlanError(
            "invalid_plan_file",
            "Choose a non-empty CSV file no larger than 1 MB.",
        )
    try:
        text = file_bytes.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        headers = [header.strip().casefold() for header in (reader.fieldnames or [])]
        if len(headers) != len(set(headers)) or not {"plan_year", "title"}.issubset(headers):
            raise OperationalPlanError(
                "invalid_plan_file",
                "The CSV needs unique column headers including plan_year and title.",
            )
        if set(headers) - CSV_FIELDS:
            raise OperationalPlanError(
                "invalid_plan_file",
                "The CSV includes an unsupported column. Check the README for supported fields.",
            )
        reader.fieldnames = headers
        rows = list(reader)
    except UnicodeDecodeError as error:
        raise OperationalPlanError(
            "invalid_plan_file",
            "The CSV must use UTF-8 text encoding.",
        ) from error
    except csv.Error as error:
        raise OperationalPlanError(
            "invalid_plan_file",
            "The CSV file could not be read.",
        ) from error

    if not rows or len(rows) > MAX_CSV_ROWS:
        raise OperationalPlanError(
            "invalid_plan_file",
            "The CSV must contain between 1 and 500 activity rows.",
        )

    parsed: list[dict[str, Any]] = []
    for index, row in enumerate(rows, start=2):
        if None in row:
            raise OperationalPlanError(
                "invalid_plan_file",
                f"Check the number of CSV columns on row {index}.",
            )
        record: dict[str, Any] = {
            key: row.get(key, "") or ""
            for key in CSV_FIELDS
            if key not in LIST_FIELDS
        }
        for key in LIST_FIELDS:
            record[key] = [
                item.strip()
                for item in str(row.get(key, "") or "").split("|")
                if item.strip()
            ]
        if not record["status"]:
            record["status"] = "not_started"
        if not record["progress_mode"]:
            record["progress_mode"] = "manual"
        if not record["completion_percent"]:
            record["completion_percent"] = 0
        try:
            parsed.append(
                OperationalActivityInput.model_validate(record).model_dump(mode="json")
            )
        except ValidationError as error:
            raise OperationalPlanError(
                "invalid_plan_file",
                f"Check the activity details on CSV row {index}.",
            ) from error

    records = [
        {
            **fields,
            "id": str(uuid4()),
            "source_type": "imported_csv",
            "verification": "User-provided; not independently verified.",
            "created_at": _now_utc(),
            "updated_at": _now_utc(),
        }
        for fields in parsed
    ]
    state = get_state()
    with state.lock:
        existing_codes = {
            str(activity.get("activity_code", "")).casefold()
            for activity in state.operational_activities.values()
            if activity.get("activity_code")
        }
        imported_codes = [
            str(activity["activity_code"]).casefold()
            for activity in records
            if activity["activity_code"]
        ]
        if (
            len(imported_codes) != len(set(imported_codes))
            or existing_codes.intersection(imported_codes)
        ):
            raise OperationalPlanError(
                "duplicate_activity_code",
                "The CSV contains an activity code that is already in use.",
                409,
            )
        state.operational_activities.update(
            {activity["id"]: activity for activity in records}
        )
        tasks = [dict(task) for task in state.tasks.values()]
    return [_with_task_progress(activity, tasks) for activity in records]
