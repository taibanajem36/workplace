from flask import Blueprint

api_blueprint = Blueprint("api", __name__)
web_blueprint = Blueprint("web", __name__)

from app.routes import auth, assistant, calendar, dashboard, demo_mode, documents, health, meetings, operational_plan, pages, planner, productivity, reports, settings, tasks  # noqa: E402,F401
