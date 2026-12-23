from flask import jsonify, request
from pydantic import ValidationError

from app.routes import api_blueprint
from app.services.time_away_service import with_time_away_warnings
from app.services.operational_plan_service import (
    OperationalPlanError,
    create_activity,
    delete_activity,
    import_activities,
    list_activities,
    update_activity,
)

ACTIVITY_STATUSES = {
    "not_started",
    "in_progress",
    "on_hold",
    "completed",
    "cancelled",
}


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


def _service_error(error: OperationalPlanError):
    return _error(error.code, error.message, error.status)


@api_blueprint.get("/operational-plan")
def read_operational_plan():
    raw_year = request.args.get("year", "")
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "")
    if len(search) > 100 or (status and status not in ACTIVITY_STATUSES):
        return _error("validation_error", "One or more plan filters are invalid.", 400)
    year = None
    if raw_year:
        try:
            year = int(raw_year)
        except ValueError:
            return _error("validation_error", "Choose a valid plan year.", 400)
        if not 2000 <= year <= 2100:
            return _error("validation_error", "Choose a valid plan year.", 400)
    result = list_activities(year=year, search=search, status=status)
    return jsonify({"success": True, "data": result, "error": None})


@api_blueprint.post("/operational-plan")
def add_operational_activity():
    try:
        activity = create_activity(request.get_json(silent=True))
    except ValidationError:
        return _error("validation_error", "Please check the activity details.", 400)
    except OperationalPlanError as error:
        return _service_error(error)
    data = with_time_away_warnings({"activity": activity}, [("activity", activity)])
    return jsonify({"success": True, "data": data, "error": None}), 201


@api_blueprint.put("/operational-plan/<activity_id>")
def save_operational_activity(activity_id: str):
    try:
        activity = update_activity(activity_id, request.get_json(silent=True))
    except ValidationError:
        return _error("validation_error", "Please check the activity details.", 400)
    except OperationalPlanError as error:
        return _service_error(error)
    if activity is None:
        return _error("activity_not_found", "The operational activity was not found.", 404)
    data = with_time_away_warnings({"activity": activity}, [("activity", activity)])
    return jsonify({"success": True, "data": data, "error": None})


@api_blueprint.delete("/operational-plan/<activity_id>")
def remove_operational_activity(activity_id: str):
    try:
        deleted = delete_activity(activity_id)
    except OperationalPlanError as error:
        return _service_error(error)
    if not deleted:
        return _error("activity_not_found", "The operational activity was not found.", 404)
    return jsonify(
        {"success": True, "data": {"deleted": activity_id}, "error": None}
    )


@api_blueprint.post("/operational-plan/import")
def import_operational_plan():
    upload = request.files.get("file")
    if upload is None:
        return _error("invalid_plan_file", "Choose a CSV file to import.", 400)
    if not upload.filename or not upload.filename.casefold().endswith(".csv"):
        return _error("invalid_plan_file", "Choose a file with a .csv extension.", 400)
    try:
        activities = import_activities(upload.stream.read(1_000_001))
    except OperationalPlanError as error:
        return _service_error(error)
    data = with_time_away_warnings(
        {"activities": activities, "count": len(activities)},
        [("activity", activity) for activity in activities],
    )
    return jsonify(
        {
            "success": True,
            "data": data,
            "error": None,
        }
    ), 201
