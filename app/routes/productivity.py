from flask import jsonify, request
from pydantic import ValidationError

from app.routes import api_blueprint
from app.services.time_away_service import with_time_away_warnings
from app.services.groq_service import (
    GroqServiceError,
    consume_rate_limit,
    generate_productivity_insights,
)
from app.services.productivity_service import (
    ProductivityError,
    create_goal,
    delete_goal,
    list_goals,
    productivity_insight_context,
    productivity_summary,
    productivity_trend,
    update_goal,
)
from app.state import get_state

PRODUCTIVITY_PERIODS = {"weekly", "monthly"}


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


def _service_error(error: ProductivityError):
    return _error(error.code, error.message, error.status)


@api_blueprint.get("/productivity/summary")
def read_productivity_summary():
    return jsonify(
        {
            "success": True,
            "data": {"summary": productivity_summary()},
            "error": None,
        }
    )


@api_blueprint.get("/productivity/reports")
def read_productivity_reports():
    period = request.args.get("period", "weekly")
    periods_raw = request.args.get("periods", "8")
    if period not in PRODUCTIVITY_PERIODS or not periods_raw.isdecimal():
        return _error(
            "validation_error",
            "Choose a weekly or monthly trend and a valid number of periods.",
            400,
        )
    periods = int(periods_raw)
    if periods < 1 or periods > 12:
        return _error(
            "validation_error",
            "Productivity trends may include between 1 and 12 periods.",
            400,
        )
    return jsonify(
        {
            "success": True,
            "data": {"trend": productivity_trend(period, periods)},
            "error": None,
        }
    )


@api_blueprint.get("/productivity/goals")
def read_productivity_goals():
    return jsonify(
        {"success": True, "data": {"goals": list_goals()}, "error": None}
    )


@api_blueprint.post("/productivity/goals")
def add_productivity_goal():
    try:
        goal = create_goal(request.get_json(silent=True))
    except ValidationError:
        return _error(
            "validation_error",
            "Check the goal title, target date, priority, category, and status.",
            400,
        )
    except ProductivityError as error:
        return _service_error(error)
    data = with_time_away_warnings({"goal": goal}, [("goal", goal)])
    return jsonify({"success": True, "data": data, "error": None}), 201


@api_blueprint.put("/productivity/goals/<goal_id>")
def save_productivity_goal(goal_id: str):
    try:
        goal = update_goal(goal_id, request.get_json(silent=True))
    except ValidationError:
        return _error(
            "validation_error",
            "Check the goal title, target date, priority, category, and status.",
            400,
        )
    except ProductivityError as error:
        return _service_error(error)
    if goal is None:
        return _error("goal_not_found", "The productivity goal was not found.", 404)
    data = with_time_away_warnings({"goal": goal}, [("goal", goal)])
    return jsonify({"success": True, "data": data, "error": None})


@api_blueprint.delete("/productivity/goals/<goal_id>")
def remove_productivity_goal(goal_id: str):
    if not delete_goal(goal_id):
        return _error("goal_not_found", "The productivity goal was not found.", 404)
    return jsonify(
        {"success": True, "data": {"deleted": goal_id}, "error": None}
    )


@api_blueprint.post("/productivity/insights")
@api_blueprint.post("/assistant/insights")
def get_productivity_insights():
    if not consume_rate_limit(request.remote_addr or "local"):
        return _error(
            "ai_rate_limited",
            "You have sent several AI requests recently. Please wait a minute and try again.",
            429,
        )
    context = productivity_insight_context()
    state = get_state()
    with state.lock:
        language = str(state.profile.get("preferred_language", "en"))
    try:
        insights = generate_productivity_insights(context, language)
    except GroqServiceError as error:
        return _error(error.code, error.message, error.status)
    return jsonify(
        {
            "success": True,
            "data": {
                "insights": insights.model_dump(mode="json"),
                "evidence_facts": context["evidence_facts"],
                "source_note": (
                    "AI-generated suggestions based only on session evidence; "
                    "not a scientific or psychological assessment."
                ),
            },
            "error": None,
        }
    )
