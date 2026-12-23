from __future__ import annotations

from flask import jsonify, request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Literal

from app.routes import api_blueprint
from app.services.assistant_context_service import build_relevant_context
from app.services.groq_service import (
    ConversationTurn,
    GroqServiceError,
    ask_assistant,
    consume_rate_limit,
    estimate_task_duration,
)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=4000)
    history: list[ConversationTurn] = Field(default_factory=list, max_length=8)


class DurationEstimateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    task_type: Literal[
        "operational",
        "project",
        "administration",
        "meeting_follow_up",
        "other",
    ] = "other"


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


@api_blueprint.post("/chat")
def chat():
    try:
        payload = ChatRequest.model_validate(request.get_json(silent=True))
    except ValidationError:
        return _error(
            "validation_error",
            "Enter a message of up to 4,000 characters and try again.",
            400,
        )

    if not consume_rate_limit(request.remote_addr or "local"):
        return _error(
            "ai_rate_limited",
            "You have sent several AI requests recently. Please wait a minute and try again.",
            429,
        )

    context = build_relevant_context(payload.message)
    try:
        response = ask_assistant(payload.message, payload.history, context)
    except GroqServiceError as error:
        return _error(error.code, error.message, error.status)

    return jsonify(
        {
            "success": True,
            "data": {
                "assistant": response.model_dump(mode="json"),
                "suggestions_require_confirmation": True,
            },
            "error": None,
        }
    )


@api_blueprint.post("/assistant/estimate-duration")
def estimate_duration():
    try:
        payload = DurationEstimateRequest.model_validate(request.get_json(silent=True))
    except ValidationError:
        return _error(
            "validation_error",
            "Add a task title and choose a valid task type before requesting an estimate.",
            400,
        )
    if not consume_rate_limit(request.remote_addr or "local"):
        return _error(
            "ai_rate_limited",
            "You have sent several AI requests recently. Please wait a minute and try again.",
            429,
        )
    try:
        estimate = estimate_task_duration(
            payload.title,
            payload.description,
            payload.task_type,
        )
    except GroqServiceError as error:
        return _error(error.code, error.message, error.status)
    return jsonify(
        {
            "success": True,
            "data": {"estimate": estimate.model_dump(mode="json")},
            "error": None,
        }
    )
