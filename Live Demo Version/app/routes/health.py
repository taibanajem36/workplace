from flask import jsonify

from app.routes import api_blueprint


@api_blueprint.get("/health")
def health_check():
    return jsonify(
        {
            "success": True,
            "data": {"status": "ok", "application": "My Work Assistant AI"},
            "error": None,
        }
    )
