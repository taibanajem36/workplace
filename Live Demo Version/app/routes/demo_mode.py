from flask import jsonify, request

from app.routes import api_blueprint
from app.state import get_state

MODES = {"ai_enabled", "human_control", "manual_fallback"}


@api_blueprint.route("/demo-mode", methods=["GET", "PUT"])
def demo_mode():
    state = get_state()
    if request.method == "PUT":
        payload = request.get_json(silent=True)
        if (
            not isinstance(payload, dict)
            or set(payload) != {"mode"}
            or not isinstance(payload["mode"], str)
            or payload["mode"] not in MODES
        ):
            return jsonify({
                "success": False,
                "data": None,
                "error": {"code": "invalid_demo_mode", "message": "Choose a valid live demo mode."},
            }), 400
        with state.lock:
            state.demo_mode = payload["mode"]
    with state.lock:
        mode = state.demo_mode
    return jsonify({"success": True, "data": {"mode": mode}, "error": None})
