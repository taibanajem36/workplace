from flask import jsonify, request
from pydantic import ValidationError

from app.routes import api_blueprint
from app.services.time_away_service import with_time_away_warnings
from app.services.task_conflict_service import task_schedule_warnings
from app.services.task_service import (
    TaskInput,
    TaskDependencyError,
    TaskLinkError,
    create_task,
    delete_task,
    list_tasks,
    update_task,
)

TASK_STATUSES = {
    "not_started",
    "in_progress",
    "on_hold",
    "completed",
    "cancelled",
}
TASK_PRIORITIES = {"critical", "high", "medium", "low"}


def _task_warnings(task):
    if task.get("status") in {"completed", "cancelled"}:
        return {"schedule_warnings": []}
    data = with_time_away_warnings({}, [("task", task)])
    data["schedule_warnings"] = task_schedule_warnings(task)
    return data


@api_blueprint.post("/tasks/check")
@api_blueprint.post("/tasks/<task_id>/check")
def check_task_conflicts(task_id=None):
    try:
        task = TaskInput.model_validate(request.get_json()).model_dump(mode="json")
    except ValidationError:
        return _error("validation_error", "Check the task details: times require one date, both times, and an end time after the start.", 400)
    if task_id:
        task["id"] = task_id
    return jsonify({"success": True, "data": _task_warnings(task), "error": None})


def _error(code: str, message: str, status: int):
    return (
        jsonify(
            {
                "success": False,
                "data": None,
                "error": {"code": code, "message": message},
            }
        ),
        status,
    )


@api_blueprint.get("/tasks")
def read_tasks():
    search = request.args.get("search", "")
    status = request.args.get("status", "")
    priority = request.args.get("priority", "")
    if (
        len(search) > 100
        or (status and status not in TASK_STATUSES)
        or (priority and priority not in TASK_PRIORITIES)
    ):
        return _error("validation_error", "One or more filters are invalid.", 400)
    tasks = list_tasks(search=search, status=status, priority=priority)
    return jsonify({"success": True, "data": {"tasks": tasks}, "error": None})


@api_blueprint.post("/tasks")
def add_task():
    try:
        task = create_task(request.get_json())
    except ValidationError:
        return _error("validation_error", "Check the task details: times require one date, both times, and an end time after the start.", 400)
    except TaskDependencyError as error:
        return _error("invalid_dependency", str(error), 400)
    except TaskLinkError as error:
        return _error("invalid_operational_activity", str(error), 400)
    data = {"task": task, **_task_warnings(task)}
    return jsonify({"success": True, "data": data, "error": None}), 201


@api_blueprint.put("/tasks/<task_id>")
def save_task(task_id: str):
    try:
        task = update_task(task_id, request.get_json())
    except ValidationError:
        return _error("validation_error", "Check the task details: times require one date, both times, and an end time after the start.", 400)
    except TaskDependencyError as error:
        return _error("invalid_dependency", str(error), 400)
    except TaskLinkError as error:
        return _error("invalid_operational_activity", str(error), 400)
    if task is None:
        return _error("not_found", "The requested task was not found.", 404)
    data = {"task": task, **_task_warnings(task)}
    return jsonify({"success": True, "data": data, "error": None})


@api_blueprint.delete("/tasks/<task_id>")
def remove_task(task_id: str):
    try:
        deleted = delete_task(task_id)
    except TaskDependencyError as error:
        return _error("task_has_dependencies", str(error), 409)
    if not deleted:
        return _error("not_found", "The requested task was not found.", 404)
    return jsonify(
        {
            "success": True,
            "data": {"deleted": task_id},
            "error": None,
        }
    )
