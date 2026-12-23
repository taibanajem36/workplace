from flask import jsonify, request, session
from pydantic import ValidationError

from app.routes import api_blueprint
from app.services.settings_service import (
    get_profile,
    get_settings,
    update_profile,
    update_settings,
)


def _validation_error():
    return (
        jsonify(
            {
                "success": False,
                "data": None,
                "error": {
                    "code": "validation_error",
                    "message": "Please check the information and try again.",
                },
            }
        ),
        400,
    )


@api_blueprint.get("/profile")
def read_profile():
    return jsonify({"success": True, "data": {"profile": get_profile()}, "error": None})


@api_blueprint.put("/profile")
def save_profile():
    try:
        profile = update_profile(request.get_json())
    except ValidationError:
        return _validation_error()
    return jsonify({"success": True, "data": {"profile": profile}, "error": None})


@api_blueprint.get("/settings")
def read_settings():
    return jsonify({"success": True, "data": {"settings": get_settings()}, "error": None})


@api_blueprint.put("/settings")
def save_settings():
    try:
        settings = update_settings(request.get_json())
    except ValidationError:
        return _validation_error()
    session["preferences_complete"] = True
    return jsonify({"success": True, "data": {"settings": settings}, "error": None})
