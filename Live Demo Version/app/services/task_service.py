from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.state import get_state

TaskStatus = Literal[
    "not_started",
    "in_progress",
    "on_hold",
    "completed",
    "cancelled",
]
TaskPriority = Literal["critical", "high", "medium", "low"]
TaskType = Literal[
    "operational",
    "project",
    "administration",
    "meeting_follow_up",
    "other",
]
EnergyLevel = Literal["low", "medium", "high"]
MAX_DURATION_MINUTES = 10080


class TaskInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=2000)
    status: TaskStatus = "not_started"
    completion_percent: int | None = Field(default=None, ge=0, le=100, strict=True)
    priority: TaskPriority = "medium"
    task_type: TaskType = "other"
    energy_level: EnergyLevel = "medium"
    dependencies: list[str] = Field(default_factory=list, max_length=20)
    operational_activity_id: str | None = Field(default=None, max_length=80)
    start_date: date | None = None
    due_date: date | None = None
    start_time: str = Field(default="", pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$")
    end_time: str = Field(default="", pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$")
    estimated_duration_minutes: int | None = Field(
        default=None, ge=1, le=MAX_DURATION_MINUTES
    )
    actual_duration_minutes: int | None = Field(
        default=None, ge=0, le=MAX_DURATION_MINUTES
    )

    @field_validator("start_date", "due_date", mode="before")
    @classmethod
    def parse_optional_date(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("operational_activity_id", mode="before")
    @classmethod
    def parse_optional_activity_id(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("estimated_duration_minutes", "actual_duration_minutes", mode="before")
    @classmethod
    def parse_optional_duration(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("completion_percent", mode="before")
    @classmethod
    def parse_optional_completion_percent(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def validate_date_order(self) -> TaskInput:
        if self.start_date and self.due_date and self.due_date < self.start_date:
            raise ValueError("The deadline must be on or after the start date.")
        if bool(self.start_time) != bool(self.end_time):
            raise ValueError("Enter both task times or leave both blank.")
        if self.start_time:
            if not (self.start_date or self.due_date):
                raise ValueError("Choose a date for a timed task.")
            if self.start_date and self.due_date and self.start_date != self.due_date:
                raise ValueError("Timed tasks must be on a single date.")
            if self.start_time >= self.end_time:
                raise ValueError("The task end time must be after the start time.")
        if len(self.dependencies) != len(set(self.dependencies)):
            raise ValueError("A task dependency may only be selected once.")
        return self


class TaskDependencyError(ValueError):
    """Raised when a task dependency would be missing or circular."""


class TaskLinkError(ValueError):
    """Raised when a task references a missing operational activity."""


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _validate_dependencies(
    task_id: str | None,
    dependencies: list[str],
    tasks: dict[str, dict[str, Any]],
) -> None:
    if task_id and task_id in dependencies:
        raise TaskDependencyError("A task cannot depend on itself.")
    if any(dependency_id not in tasks for dependency_id in dependencies):
        raise TaskDependencyError("Choose existing tasks as dependencies.")

    graph = {
        existing_id: list(existing_task.get("dependencies", []))
        for existing_id, existing_task in tasks.items()
    }
    if task_id:
        graph[task_id] = dependencies

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(current_id: str) -> None:
        if current_id in visiting:
            raise TaskDependencyError("Task dependencies cannot contain a cycle.")
        if current_id in visited:
            return
        visiting.add(current_id)
        for dependency_id in graph.get(current_id, []):
            visit(dependency_id)
        visiting.remove(current_id)
        visited.add(current_id)

    for current_id in graph:
        visit(current_id)


def _validate_operational_activity(
    activity_id: str | None,
    activities: dict[str, dict[str, Any]],
) -> None:
    if activity_id and activity_id not in activities:
        raise TaskLinkError("Choose an existing operational activity.")


def create_task(payload: object) -> dict[str, object]:
    validated = TaskInput.model_validate(payload)
    task = validated.model_dump(mode="json")
    now = _now_utc()
    task.update(
        {
            "id": str(uuid4()),
            "created_at": now,
            "updated_at": now,
            "completed_at": now if task["status"] == "completed" else None,
        }
    )
    state = get_state()
    with state.lock:
        _validate_operational_activity(
            validated.operational_activity_id,
            state.operational_activities,
        )
        _validate_dependencies(None, validated.dependencies, state.tasks)
        state.tasks[task["id"]] = task
    return task.copy()


def update_task(task_id: str, payload: object) -> dict[str, object] | None:
    validated = TaskInput.model_validate(payload)
    fields = validated.model_dump(mode="json")
    state = get_state()
    with state.lock:
        existing = state.tasks.get(task_id)
        if existing is None:
            return None
        _validate_operational_activity(
            validated.operational_activity_id,
            state.operational_activities,
        )
        _validate_dependencies(task_id, validated.dependencies, state.tasks)

        completed_at = existing["completed_at"]
        if fields["status"] == "completed" and existing["status"] != "completed":
            completed_at = _now_utc()
        elif fields["status"] != "completed":
            completed_at = None

        updated = {
            **fields,
            "id": task_id,
            "created_at": existing["created_at"],
            "updated_at": _now_utc(),
            "completed_at": completed_at,
        }
        state.tasks[task_id] = updated
        return updated.copy()


def delete_task(task_id: str) -> bool:
    state = get_state()
    with state.lock:
        if any(task_id in task.get("dependencies", []) for task in state.tasks.values()):
            raise TaskDependencyError(
                "This task is a dependency for another task. Update those tasks first."
            )
        return state.tasks.pop(task_id, None) is not None


def list_tasks(
    search: str = "",
    status: str = "",
    priority: str = "",
) -> list[dict[str, object]]:
    state = get_state()
    with state.lock:
        tasks = [task.copy() for task in state.tasks.values()]

    search_term = search.casefold()
    if search_term:
        tasks = [
            task
            for task in tasks
            if any(
                search_term in str(task[field]).casefold()
                for field in ("title", "description", "notes")
            )
        ]
    if status:
        tasks = [task for task in tasks if task["status"] == status]
    if priority:
        tasks = [task for task in tasks if task["priority"] == priority]

    priority_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    tasks.sort(
        key=lambda task: (
            task["due_date"] is None,
            task["due_date"] or "9999-12-31",
            priority_rank[task["priority"]],
            task["created_at"],
        )
    )
    return tasks
