from __future__ import annotations

from datetime import date, time
from typing import Any

from flask import jsonify, request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.routes import api_blueprint
from app.services.groq_service import GroqServiceError, consume_rate_limit
from app.services.weekly_planning_service import generate_weekly_proposal
from app.services.planning_service import (
    PlanningError,
    approve_proposal,
    delete_planner_entry,
    generate_proposal,
    get_planner_overview,
    preview_proposal_change,
    reject_proposal,
    reschedule_entry,
    swap_entries,
    swap_proposal_blocks,
    update_proposal_block,
)


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date


class PlannerRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date
    end_date: date

    @model_validator(mode="after")
    def validate_range(self) -> PlannerRange:
        if self.end_date < self.start_date:
            raise ValueError("The end date must not precede the start date.")
        if (self.end_date - self.start_date).days > 30:
            raise ValueError("Planner views may cover no more than 31 days.")
        return self


class StartTimeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_time: time


class ProposalBlockInput(StartTimeInput):
    duration_minutes: int | None = Field(default=None, ge=1, le=180, strict=True)


class SwapInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: str = Field(min_length=1, max_length=64)
    target_block_id: str = Field(min_length=1, max_length=64)


class ProposalCheckInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: str = Field(min_length=1, max_length=64)
    start_time: time | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=180, strict=True)
    target_block_id: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_change(self) -> ProposalCheckInput:
        if self.target_block_id is not None:
            if self.start_time is not None or self.duration_minutes is not None:
                raise ValueError("Choose either an edit or a swap.")
        elif self.start_time is None:
            raise ValueError("Enter a start time.")
        return self


class EntrySwapInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry_id: str = Field(min_length=1, max_length=64)
    target_entry_id: str = Field(min_length=1, max_length=64)


class ApproveProposalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_target_date: str | None = None
    expected_blocks: list[dict[str, Any]] | None = None

    @model_validator(mode="after")
    def validate_snapshot(self) -> ApproveProposalInput:
        if (self.expected_target_date is None) != (self.expected_blocks is None):
            raise ValueError("Both proposal snapshot fields are required.")
        return self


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


def _service_error(error: PlanningError | GroqServiceError):
    return _error(error.code, error.message, error.status)


def _parse_planner_range():
    raw_start = request.args.get("start_date", "")
    raw_end = request.args.get("end_date", "")
    if not raw_start and not raw_end:
        today = date.today()
        return PlannerRange(start_date=today, end_date=today)
    if not raw_start or not raw_end or len(raw_start) > 10 or len(raw_end) > 10:
        raise ValueError
    return PlannerRange.model_validate(
        {"start_date": raw_start, "end_date": raw_end}
    )


@api_blueprint.get("/planner")
def read_planner():
    try:
        date_range = _parse_planner_range()
        overview = get_planner_overview(
            date_range.start_date,
            date_range.end_date,
        )
    except (ValidationError, ValueError):
        return _error(
            "validation_error",
            "Choose a valid date range of no more than 31 days.",
            400,
        )
    except PlanningError as error:
        return _service_error(error)
    return jsonify({"success": True, "data": overview, "error": None})


@api_blueprint.post("/assistant/generate-plan")
@api_blueprint.post("/planner/proposals")
def create_planner_proposal():
    try:
        payload = PlanRequest.model_validate(request.get_json(silent=True))
    except ValidationError:
        return _error("validation_error", "Choose a valid date for the proposed plan.", 400)
    if not consume_rate_limit(request.remote_addr or "local"):
        return _error(
            "ai_rate_limited",
            "You have sent several AI requests recently. Please wait a minute and try again.",
            429,
        )
    try:
        proposal = generate_proposal(payload.date)
    except (PlanningError, GroqServiceError) as error:
        return _service_error(error)
    return (
        jsonify(
            {
                "success": True,
                "data": {"proposal": proposal},
                "error": None,
            }
        ),
        201,
    )


@api_blueprint.post("/planner/weekly-proposals")
def create_weekly_proposal():
    try:
        payload = PlanRequest.model_validate(request.get_json(silent=True))
    except ValidationError:
        return _error("validation_error", "Choose a valid date for the proposed plan.", 400)
    if not consume_rate_limit(request.remote_addr or "local"):
        return _error("ai_rate_limited", "You have sent several AI requests recently. Please wait a minute and try again.", 429)
    try:
        proposal = generate_weekly_proposal(payload.date)
    except (PlanningError, GroqServiceError) as error:
        return _service_error(error)
    return jsonify({"success": True, "data": {"proposal": proposal}, "error": None}), 201


@api_blueprint.put("/planner/proposals/<proposal_id>/blocks/<block_id>")
def save_proposed_block_time(proposal_id: str, block_id: str):
    try:
        payload = ProposalBlockInput.model_validate(request.get_json(silent=True))
        proposal = update_proposal_block(
            proposal_id,
            block_id,
            payload.start_time,
            payload.duration_minutes,
        )
    except ValidationError:
        return _error("validation_error", "Enter a valid start time and duration.", 400)
    except PlanningError as error:
        return _service_error(error)
    return jsonify({"success": True, "data": {"proposal": proposal}, "error": None})


@api_blueprint.post("/planner/proposals/<proposal_id>/check")
def check_proposed_change(proposal_id: str):
    try:
        payload = ProposalCheckInput.model_validate(request.get_json(silent=True))
        result = preview_proposal_change(
            proposal_id, payload.block_id, payload.start_time,
            payload.duration_minutes, payload.target_block_id,
        )
    except ValidationError:
        return _error("validation_error", "Enter a valid start time and duration.", 400)
    except PlanningError as error:
        return _service_error(error)
    return jsonify({"success": True, "data": result, "error": None})


@api_blueprint.post("/planner/proposals/<proposal_id>/swap")
def swap_proposed_block_times(proposal_id: str):
    try:
        payload = SwapInput.model_validate(request.get_json(silent=True))
        proposal = swap_proposal_blocks(
            proposal_id,
            payload.block_id,
            payload.target_block_id,
        )
    except ValidationError:
        return _error("validation_error", "Choose two valid proposed blocks.", 400)
    except PlanningError as error:
        return _service_error(error)
    return jsonify({"success": True, "data": {"proposal": proposal}, "error": None})


@api_blueprint.post("/planner/proposals/<proposal_id>/approve")
def confirm_planner_proposal(proposal_id: str):
    try:
        body = request.get_json(silent=True)
        payload = ApproveProposalInput.model_validate({} if body is None else body)
        result = approve_proposal(
            proposal_id, payload.expected_target_date, payload.expected_blocks
        )
    except ValidationError:
        return _error("validation_error", "Review the proposal and try again.", 400)
    except PlanningError as error:
        return _service_error(error)
    return jsonify({"success": True, "data": result, "error": None})


@api_blueprint.delete("/planner/proposals/<proposal_id>")
def discard_planner_proposal(proposal_id: str):
    if not reject_proposal(proposal_id):
        return _error("proposal_not_found", "The schedule proposal was not found.", 404)
    return jsonify(
        {
            "success": True,
            "data": {"discarded": proposal_id},
            "error": None,
        }
    )


@api_blueprint.put("/planner/entries/<entry_id>")
def move_planner_entry(entry_id: str):
    try:
        payload = StartTimeInput.model_validate(request.get_json(silent=True))
        entry = reschedule_entry(entry_id, payload.start_time)
    except ValidationError:
        return _error("validation_error", "Enter a valid start time.", 400)
    except PlanningError as error:
        return _service_error(error)
    if entry is None:
        return _error("entry_not_found", "The scheduled block was not found.", 404)
    return jsonify({"success": True, "data": {"entry": entry}, "error": None})


@api_blueprint.post("/planner/entries/swap")
def swap_planner_entry_times():
    try:
        payload = EntrySwapInput.model_validate(request.get_json(silent=True))
        entries = swap_entries(payload.entry_id, payload.target_entry_id)
    except ValidationError:
        return _error("validation_error", "Choose two valid scheduled blocks.", 400)
    except PlanningError as error:
        return _service_error(error)
    return jsonify({"success": True, "data": {"entries": entries}, "error": None})


@api_blueprint.delete("/planner/entries/<entry_id>")
def remove_planner_entry(entry_id: str):
    if not delete_planner_entry(entry_id):
        return _error("entry_not_found", "The scheduled block was not found.", 404)
    return jsonify(
        {
            "success": True,
            "data": {"deleted": entry_id},
            "error": None,
        }
    )
