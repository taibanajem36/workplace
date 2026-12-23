from flask import jsonify, request
from pydantic import ValidationError

from app.routes import api_blueprint
from app.services.time_away_service import with_time_away_warnings
from app.services.meeting_service import (
    MeetingError,
    convert_follow_up_to_task,
    create_meeting,
    delete_meeting,
    list_meetings,
    update_meeting,
)

MEETING_STATUSES = {"scheduled", "completed", "cancelled", "rescheduled"}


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


def _service_error(error: MeetingError):
    return _error(error.code, error.message, error.status)


@api_blueprint.get("/meetings")
def read_meetings():
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "")
    if len(search) > 100 or (status and status not in MEETING_STATUSES):
        return _error("validation_error", "One or more meeting filters are invalid.", 400)
    return jsonify(
        {
            "success": True,
            "data": {"meetings": list_meetings(search=search, status=status)},
            "error": None,
        }
    )


@api_blueprint.post("/meetings")
def add_meeting():
    try:
        result = create_meeting(request.get_json(silent=True))
    except ValidationError:
        return _error("validation_error", "Please check the meeting details.", 400)
    except MeetingError as error:
        return _service_error(error)
    result = with_time_away_warnings(result, [("meeting", result["meeting"])])
    return jsonify({"success": True, "data": result, "error": None}), 201


@api_blueprint.put("/meetings/<meeting_id>")
def save_meeting(meeting_id: str):
    try:
        result = update_meeting(meeting_id, request.get_json(silent=True))
    except ValidationError:
        return _error("validation_error", "Please check the meeting details.", 400)
    except MeetingError as error:
        return _service_error(error)
    if result is None:
        return _error("meeting_not_found", "The meeting was not found.", 404)
    result = with_time_away_warnings(result, [("meeting", result["meeting"])])
    return jsonify({"success": True, "data": result, "error": None})


@api_blueprint.delete("/meetings/<meeting_id>")
def remove_meeting(meeting_id: str):
    if not delete_meeting(meeting_id):
        return _error("meeting_not_found", "The meeting was not found.", 404)
    return jsonify(
        {"success": True, "data": {"deleted": meeting_id}, "error": None}
    )


@api_blueprint.post("/meetings/<meeting_id>/follow-ups/<action_id>/task")
def add_follow_up_task(meeting_id: str, action_id: str):
    try:
        result = convert_follow_up_to_task(meeting_id, action_id)
    except MeetingError as error:
        return _service_error(error)
    return jsonify({"success": True, "data": result, "error": None}), 201
