from __future__ import annotations

from datetime import date

from flask import jsonify, request
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from app.routes import api_blueprint
from app.services.time_away_service import with_time_away_warnings
from app.services.calendar_service import (
    CalendarError,
    create_calendar_event,
    create_leave,
    create_public_holiday,
    delete_calendar_event,
    delete_leave,
    delete_public_holiday,
    get_calendar_overview,
    import_public_holidays,
    list_public_holidays,
    preview_leave_schedule_conflicts,
    update_calendar_event,
    update_leave,
    update_public_holiday,
)


class CalendarRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date
    end_date: date

    @model_validator(mode="after")
    def validate_range(self) -> CalendarRange:
        if self.end_date < self.start_date:
            raise ValueError("The end date must not precede the start date.")
        if (self.end_date - self.start_date).days > 62:
            raise ValueError("Calendar views may cover no more than 63 days.")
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


def _service_error(error: CalendarError):
    return _error(error.code, error.message, error.status)


def _parse_range() -> CalendarRange:
    raw_start = request.args.get("start_date", "")
    raw_end = request.args.get("end_date", "")
    if not raw_start and not raw_end:
        today = date.today()
        return CalendarRange(start_date=today, end_date=today)
    if not raw_start or not raw_end or len(raw_start) > 10 or len(raw_end) > 10:
        raise ValueError
    return CalendarRange.model_validate(
        {"start_date": raw_start, "end_date": raw_end}
    )


@api_blueprint.get("/calendar")
def read_calendar():
    try:
        date_range = _parse_range()
        raw_year = request.args.get("year", "")
        year = int(raw_year) if raw_year else date_range.start_date.year
        if year < 1 or year > 9999:
            raise ValueError
        overview = get_calendar_overview(
            date_range.start_date,
            date_range.end_date,
            year=year,
        )
    except (ValidationError, ValueError):
        return _error(
            "validation_error",
            "Choose a valid calendar range of no more than 63 days.",
            400,
        )
    except CalendarError as error:
        return _service_error(error)
    return jsonify({"success": True, "data": overview, "error": None})


@api_blueprint.post("/calendar/events")
def add_calendar_event():
    try:
        event = create_calendar_event(request.get_json(silent=True))
    except ValidationError:
        return _error("validation_error", "Please check the calendar event details.", 400)
    except CalendarError as error:
        return _service_error(error)
    data = with_time_away_warnings({"event": event}, [("event", event)])
    return jsonify({"success": True, "data": data, "error": None}), 201


@api_blueprint.put("/calendar/events/<event_id>")
def save_calendar_event(event_id: str):
    try:
        event = update_calendar_event(event_id, request.get_json(silent=True))
    except ValidationError:
        return _error("validation_error", "Please check the calendar event details.", 400)
    except CalendarError as error:
        return _service_error(error)
    if event is None:
        return _error("event_not_found", "The calendar event was not found.", 404)
    data = with_time_away_warnings({"event": event}, [("event", event)])
    return jsonify({"success": True, "data": data, "error": None})


@api_blueprint.delete("/calendar/events/<event_id>")
def remove_calendar_event(event_id: str):
    if not delete_calendar_event(event_id):
        return _error("event_not_found", "The calendar event was not found.", 404)
    return jsonify({"success": True, "data": {"deleted": event_id}, "error": None})


@api_blueprint.post("/calendar/leave/conflicts")
def preview_leave_conflicts():
    try:
        warnings = preview_leave_schedule_conflicts(request.get_json(silent=True))
    except ValidationError:
        return _error("validation_error", "Please check the leave dates and details.", 400)
    except CalendarError as error:
        return _service_error(error)
    return jsonify({"success": True, "data": {"schedule_warnings": warnings}, "error": None})


@api_blueprint.post("/calendar/leave")
def add_leave():
    try:
        result = create_leave(request.get_json(silent=True))
    except ValidationError:
        return _error("validation_error", "Please check the leave dates and details.", 400)
    except CalendarError as error:
        return _service_error(error)
    return jsonify({"success": True, "data": result, "error": None}), 201


@api_blueprint.put("/calendar/leave/<leave_id>")
def save_leave(leave_id: str):
    try:
        result = update_leave(leave_id, request.get_json(silent=True))
    except ValidationError:
        return _error("validation_error", "Please check the leave dates and details.", 400)
    except CalendarError as error:
        return _service_error(error)
    if result is None:
        return _error("leave_not_found", "The leave record was not found.", 404)
    return jsonify({"success": True, "data": result, "error": None})


@api_blueprint.delete("/calendar/leave/<leave_id>")
def remove_leave(leave_id: str):
    if not delete_leave(leave_id):
        return _error("leave_not_found", "The leave record was not found.", 404)
    return jsonify({"success": True, "data": {"deleted": leave_id}, "error": None})


@api_blueprint.get("/calendar/holidays")
def read_holidays():
    raw_year = request.args.get("year", "")
    country = request.args.get("country", "").strip()
    region = request.args.get("region", "").strip()
    if len(country) > 100 or len(region) > 100:
        return _error("validation_error", "The country or region filter is too long.", 400)
    year = None
    if raw_year:
        try:
            year = int(raw_year)
        except ValueError:
            return _error("validation_error", "Choose a valid holiday year.", 400)
        if year < 1 or year > 9999:
            return _error("validation_error", "Choose a valid holiday year.", 400)
    try:
        holidays = list_public_holidays(year=year, country=country, region=region)
    except CalendarError as error:
        return _service_error(error)
    return jsonify(
        {
            "success": True,
            "data": {
                "year": year,
                "country": country,
                "region": region,
                "holidays": holidays,
            },
            "error": None,
        }
    )


@api_blueprint.post("/calendar/holidays")
def add_holiday():
    try:
        holiday = create_public_holiday(request.get_json(silent=True))
    except ValidationError:
        return _error(
            "validation_error",
            "Enter a holiday name, valid date range, country, and source.",
            400,
        )
    except CalendarError as error:
        return _service_error(error)
    return jsonify({"success": True, "data": {"holiday": holiday}, "error": None}), 201


@api_blueprint.put("/calendar/holidays/<holiday_id>")
def save_holiday(holiday_id: str):
    try:
        holiday = update_public_holiday(
            holiday_id,
            request.get_json(silent=True),
        )
    except ValidationError:
        return _error(
            "validation_error",
            "Enter a holiday name, valid date range, country, and source.",
            400,
        )
    except CalendarError as error:
        return _service_error(error)
    if holiday is None:
        return _error("holiday_not_found", "The public holiday was not found.", 404)
    return jsonify({"success": True, "data": {"holiday": holiday}, "error": None})


@api_blueprint.delete("/calendar/holidays/<holiday_id>")
def remove_holiday(holiday_id: str):
    if not delete_public_holiday(holiday_id):
        return _error("holiday_not_found", "The public holiday was not found.", 404)
    return jsonify({"success": True, "data": {"deleted": holiday_id}, "error": None})


@api_blueprint.post("/calendar/holidays/import")
def import_holidays():
    upload = request.files.get("file")
    if upload is None:
        return _error(
            "invalid_holiday_file",
            "Choose a CSV file to import.",
            400,
        )
    if not upload.filename or not upload.filename.casefold().endswith(".csv"):
        return _error(
            "invalid_holiday_file",
            "The holiday import file must have a .csv extension.",
            400,
        )
    try:
        holidays = import_public_holidays(upload.stream.read(1_000_001))
    except CalendarError as error:
        return _service_error(error)
    return (
        jsonify(
            {
                "success": True,
                "data": {"holidays": holidays, "count": len(holidays)},
                "error": None,
            }
        ),
        201,
    )
