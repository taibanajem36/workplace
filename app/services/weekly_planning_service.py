from copy import deepcopy
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

from app.services.groq_service import PlannerAIResponse, propose_task_order
from app.services.planning_service import (
    PlanningError, WEEKDAYS, _active_record, _build_blocks, _created_at, _day_constraints,
    _eligible_tasks, _plan_context, _state_snapshot, _time_from_minute, _validate_ai_choices,
)
from app.state import get_state


def generate_weekly_proposal(start_date: date) -> dict[str, Any]:
    state = get_state()
    snapshot = _state_snapshot(state)
    profile = snapshot["profile"]
    working_days = profile.get("working_days", [])
    if not working_days or not profile.get("work_start") or not profile.get("work_end"):
        raise PlanningError("working_hours_required", "Set your working hours and at least one working day in Settings before planning.")
    if not any(day in WEEKDAYS for day in working_days):
        raise PlanningError("working_hours_invalid", "Your configured working hours need to be corrected before planning.")
    dates = []
    current = start_date
    while len(dates) < 5:
        if WEEKDAYS[current.weekday()] in working_days:
            dates.append(current)
        if len(dates) < 5:
            try:
                current += timedelta(days=1)
            except OverflowError as error:
                raise PlanningError("validation_error", "Choose an earlier start date.") from error
    constraints_by_day = {}
    eligible_by_day = {}
    days = []
    blocked_by_id = {}
    already_planned = {
        entry.get("task_id") for entry in snapshot["planner_entries"].values()
        if entry.get("date") in {day.isoformat() for day in dates}
        and entry.get("task_id") and _active_record(entry)
    }
    for task_id, task in snapshot["tasks"].items():
        if task.get("status") in {"not_started", "in_progress", "on_hold"} and task.get("start_time") and task.get("end_time") and (
            task.get("start_date") or task.get("due_date")
        ) in {day.isoformat() for day in dates}:
            already_planned.add(task_id)
    all_eligible = {}
    for day in dates:
        try:
            constraints = _day_constraints(snapshot, day)
        except PlanningError as error:
            if error.code not in {"public_holiday", "recorded_leave"}:
                raise
            days.append({"date": day.isoformat(), "reason_code": error.code, "reason": error.message})
            continue
        if not constraints["available_minutes"]:
            days.append({"date": day.isoformat(), "reason_code": "no_time", "reason": "No working time remains after your recorded commitments."})
            continue
        eligible, blocked = _eligible_tasks(snapshot, day)
        blocked_by_id.update({item["task_id"]: item for item in blocked})
        eligible = [task for task in eligible if task["id"] not in already_planned]
        constraints_by_day[day] = constraints
        eligible_by_day[day] = eligible
        all_eligible.update({task["id"]: task for task in eligible})
        days.append({"date": day.isoformat(), "reason_code": "", "reason": ""})
    eligible_tasks = list(all_eligible.values())[:30]
    if eligible_tasks:
        context_day = next(iter(constraints_by_day))
        context = _plan_context(context_day, profile, snapshot["settings"],
                                eligible_tasks, constraints_by_day[context_day], snapshot)
        context["planning_period"] = "five_working_days"
        context["target_date"] = start_date.isoformat()
        start_dates = {task["id"]: task.get("start_date") for task in eligible_tasks}
        for task_context in context["eligible_tasks"]:
            task_context["start_date"] = start_dates[task_context["task_id"]]
        context["available_minutes"] = sum(item["available_minutes"] for item in constraints_by_day.values())
        context["daily_availability"] = [
            {
                "date": day.isoformat(),
                "available_minutes": constraints["available_minutes"],
                "available_intervals": [
                    {"start": _time_from_minute(interval["start"]), "end": _time_from_minute(interval["end"])}
                    for interval in constraints["available_intervals"]
                ],
            }
            for day, constraints in constraints_by_day.items()
        ]
        response = propose_task_order(context)
        choices = _validate_ai_choices(response, eligible_tasks)
    else:
        response = PlannerAIResponse(summary="No eligible tasks fit the available working days.", tasks=[])
        choices = []
    remaining = list(choices)
    blocks = []
    for day in dates:
        if day not in constraints_by_day:
            continue
        eligible_ids = {task["id"] for task in eligible_by_day[day]}
        candidates = [(task, duration) for task, duration in remaining if task["id"] in eligible_ids]
        day_blocks, _ = _build_blocks(day, candidates, constraints_by_day[day], [], [])
        scheduled = {block["task_id"] for block in day_blocks if block["kind"] == "task"}
        blocks.extend(day_blocks)
        remaining = [(task, duration) for task, duration in remaining if task["id"] not in scheduled]
    scheduled_ids = {block["task_id"] for block in blocks if block["kind"] == "task"}
    unscheduled = [
        {"task_id": task["id"], "title": task["title"], "reason": "Not included in the proposed working days."}
        for task in eligible_tasks if task["id"] not in scheduled_ids
    ]
    unscheduled_ids = {item["task_id"] for item in unscheduled}
    unscheduled.extend(
        item for task_id, item in blocked_by_id.items()
        if task_id not in scheduled_ids and task_id not in already_planned and task_id not in unscheduled_ids
    )
    proposal = {
        "id": str(uuid4()), "kind": "weekly", "target_date": start_date.isoformat(),
        "end_date": dates[-1].isoformat(), "summary": response.summary, "days": days,
        "blocks": blocks, "unscheduled_tasks": unscheduled, "created_at": _created_at(),
    }
    with state.lock:
        if len(state.planner_proposals) >= 25:
            oldest_id = min(state.planner_proposals, key=lambda key: state.planner_proposals[key]["created_at"])
            state.planner_proposals.pop(oldest_id)
        state.planner_proposals[proposal["id"]] = deepcopy(proposal)
    return proposal
