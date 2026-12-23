from __future__ import annotations

from urllib.parse import urlsplit
from threading import RLock

from flask import Flask, jsonify, request, session
from werkzeug.exceptions import HTTPException

from app.config import Config
from app.routes import api_blueprint, web_blueprint
from app.routes.auth import get_authenticated_account
from app.state import ApplicationState, get_state

_STATE_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_AI_ENDPOINT_ALTERNATIVES = {
    "api.chat": "Use My Tasks to create or edit tasks manually.",
    "api.estimate_duration": "Enter a duration manually in the task form.",
    "api.create_planner_proposal": "Use Calendar to add events manually and My Tasks to manage work.",
    "api.analyze_document": "Download and review the document manually; add tasks in My Tasks.",
    "api.draft_report": "Generate a non-AI report or write your draft manually.",
    "api.get_productivity_insights": "Review the non-AI productivity summary and goals.",
}


def _is_same_origin(value: str) -> bool:
    try:
        origin = urlsplit(value)
    except ValueError:
        return False
    return (
        bool(origin.scheme and origin.netloc)
        and origin.scheme.casefold() == request.scheme.casefold()
        and origin.netloc.casefold() == request.host.casefold()
    )


def create_app(test_config: dict[str, object] | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    app.extensions["application_state"] = ApplicationState()
    app.extensions["accounts"] = {}
    app.extensions["accounts_lock"] = RLock()
    app.register_blueprint(api_blueprint, url_prefix="/api")
    app.register_blueprint(web_blueprint)

    @app.before_request
    def reject_cross_origin_writes():
        if request.method not in _STATE_CHANGING_METHODS:
            return None

        origin = request.headers.get("Origin")
        fetch_site = request.headers.get("Sec-Fetch-Site", "").casefold()
        referrer = request.referrer
        if (
            (origin is not None and not _is_same_origin(origin))
            or fetch_site not in {"", "same-origin", "none"}
            or (referrer is not None and not _is_same_origin(referrer))
        ):
            return (
                jsonify(
                    {
                        "success": False,
                        "data": None,
                        "error": {
                            "code": "cross_origin_write_rejected",
                            "message": "Cross-origin changes are not allowed.",
                        },
                    }
                ),
                403,
            )
        return None

    @app.before_request
    def require_sign_in_and_preferences():
        if not request.path.startswith("/api/") or request.endpoint is None:
            return None
        if request.path == "/api/health" or request.path.startswith("/api/auth/"):
            return None
        if get_authenticated_account() is None:
            return jsonify(success=False, data=None, error={"code": "sign_in_required", "message": "Please sign in."}), 401
        if not session.get("preferences_complete") and request.path not in {"/api/settings", "/api/profile"}:
            return jsonify(success=False, data=None, error={"code": "preferences_required", "message": "Save your preferences in Settings first."}), 403
        return None

    @app.before_request
    def enforce_demo_mode():
        alternative = _AI_ENDPOINT_ALTERNATIVES.get(request.endpoint or "")
        if request.method != "POST" or alternative is None:
            return None
        state = get_state()
        with state.lock:
            blocked = state.demo_mode == "manual_fallback"
        if blocked:
            return jsonify({
                "success": False,
                "data": None,
                "error": {
                    "code": "ai_simulated_unavailable",
                    "message": f"AI is unavailable in this demonstration (simulated). {alternative}",
                },
            }), 503
        return None

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'self'; object-src 'none'; "
            "frame-ancestors 'none'; form-action 'self'; script-src 'self'; "
            "style-src 'self'; img-src 'self' data:; connect-src 'self'",
        )
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        status = error.code or 500
        message = {
            404: "The requested resource was not found.",
            405: "This method is not allowed for the requested resource.",
            413: "The request exceeds the allowed size.",
        }.get(status, "The request could not be completed.")
        return (
            jsonify(
                {
                    "success": False,
                    "data": None,
                    "error": {
                        "code": (error.name or "http_error").lower().replace(" ", "_"),
                        "message": message,
                    },
                }
            ),
            status,
        )

    @app.errorhandler(Exception)
    def handle_unexpected_error(error: Exception):
        app.logger.error("Unhandled application error (%s)", type(error).__name__)
        return (
            jsonify(
                {
                    "success": False,
                    "data": None,
                    "error": {
                        "code": "internal_server_error",
                        "message": "An unexpected error occurred. Please try again.",
                    },
                }
            ),
            500,
        )

    return app
