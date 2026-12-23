from __future__ import annotations

from datetime import date
from typing import Any

from app.services.calendar_service import holiday_period, holidays_for_profile
from app.state import get_state


def time_away_warnings(
    records: list[tuple[str, dict[str, Any]]],
    *,
    snapshot: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    if snapshot is None:
        state = get_state()
        with state.lock:
            snapshot = {
                "leave_records": {key: dict(record) for key, record in state.leave_records.items()},
                "public_holidays": {key: dict(record) for key, record in state.public_holidays.items()},
                "profile": dict(state.profile),
            }
    leaves = list(snapshot["leave_records"].values())
    holidays = holidays_for_profile(list(snapshot["public_holidays"].values()), snapshot["profile"])

    periods: list[tuple[str, str, date, date]] = []
    for leave in leaves:
        if leave.get("status") in {"cancelled", "completed", "rejected", "declined"}:
            continue
        start = date.fromisoformat(leave["start_date"])
        end = date.fromisoformat(leave["end_date"])
        periods.append(("leave", str(leave.get("description") or ""), start, end))
    for holiday in holidays:
        start, end = holiday_period(holiday)
        periods.append(("holiday", str(holiday.get("name") or ""), start, end))

    warnings = []
    for kind, record in records:
        if kind == "task":
            start_value = record.get("start_date") or record.get("due_date")
            end_value = record.get("due_date") or record.get("start_date")
        elif kind == "event":
            start_value = record.get("date")
            end_value = record.get("end_date") or start_value
        else:
            start_value = record.get("date") if kind == "meeting" else record.get("target_date")
            end_value = start_value
        if not start_value or not end_value:
            continue
        start = date.fromisoformat(start_value)
        end = date.fromisoformat(end_value)
        for away_type, away_title, away_start, away_end in periods:
            if start <= away_end and away_start <= end:
                warnings.append(
                    {
                        "item_type": kind,
                        "item_title": str(record["title"]),
                        "type": away_type,
                        "title": away_title,
                        "start_date": max(start, away_start).isoformat(),
                        "end_date": min(end, away_end).isoformat(),
                    }
                )
    return warnings


def with_time_away_warnings(
    data: dict[str, Any],
    records: list[tuple[str, dict[str, Any]]],
) -> dict[str, Any]:
    warnings = time_away_warnings(records)
    if warnings:
        return {**data, "time_away_warnings": warnings}
    return data
