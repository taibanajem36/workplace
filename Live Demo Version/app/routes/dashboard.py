from flask import jsonify, request

from app.routes import api_blueprint
from app.services.dashboard_service import build_dashboard


@api_blueprint.get("/dashboard")
def read_dashboard():
    return jsonify(
        {
            "success": True,
            "data": build_dashboard(
                status=request.args.get("status", ""),
                priority=request.args.get("priority", ""),
            ),
            "error": None,
        }
    )
