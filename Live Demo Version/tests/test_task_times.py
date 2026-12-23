from datetime import date

import pytest

from app import create_app
from app.services.planning_service import _day_constraints, _eligible_tasks, _state_snapshot
from app.state import get_state


@pytest.fixture
def setup():
    app = create_app({"TESTING": True})
    client = app.test_client()
    assert client.put("/api/profile", json={
        "country": "Exampleland", "working_days": ["monday", "tuesday", "wednesday",
        "thursday", "friday", "saturday", "sunday"],
        "work_start": "09:00", "work_end": "17:00",
    }).status_code == 200
    return app, client


def task(title="Task", **extra):
    return {"title": title, "start_date": "2027-01-05", "due_date": "2027-01-05", **extra}


@pytest.mark.parametrize("changes", [
    {"start_time": "09:00"},
    {"end_time": "10:00"},
    {"start_time": "10:00", "end_time": "09:00"},
    {"start_time": "10:00", "end_time": "10:00"},
    {"start_time": "25:00", "end_time": "26:00"},
    {"start_time": "09:00", "end_time": "10:00", "due_date": "2027-01-06"},
    {"start_time": "09:00", "end_time": "10:00", "start_date": "", "due_date": ""},
])
def test_invalid_timed_tasks_rejected_by_check_and_save(setup, changes):
    _, client = setup
    for path in ("/api/tasks/check", "/api/tasks"):
        response = client.post(path, json=task(**changes))
        assert response.status_code == 400
    assert client.get("/api/tasks").get_json()["data"]["tasks"] == []


def test_timed_task_preflight_detects_overlaps_and_excludes_self(setup):
    app, client = setup
    first = client.post("/api/tasks", json=task("First", start_time="10:00", end_time="11:00")).get_json()["data"]["task"]
    assert client.post("/api/calendar/events", json={
        "title": "Call", "date": "2027-01-05", "start_time": "10:30", "end_time": "11:30",
    }).status_code == 201
    assert client.post("/api/meetings", json={
        "title": "Meeting", "date": "2027-01-05", "start_time": "10:45", "end_time": "11:15",
    }).status_code == 201
    with app.app_context():
        get_state().planner_entries["block"] = {
            "title": "Focus block", "date": "2027-01-05",
            "start_time": "10:15", "end_time": "10:45",
        }
    payload = task("Second", start_time="10:45", end_time="11:00")
    response = client.post("/api/tasks/check", json=payload)
    assert response.status_code == 200
    found = response.get_json()["data"]["schedule_warnings"]
    assert {(warning["type"], warning["title"]) for warning in found} == {
        ("task", "First"), ("event", "Call"), ("meeting", "Meeting"),
    }
    assert len(client.get("/api/tasks").get_json()["data"]["tasks"]) == 1
    earlier = client.post("/api/tasks/check", json=task("Earlier", start_time="10:20", end_time="10:30"))
    assert ("planner", "Focus block") in {
        (warning["type"], warning["title"])
        for warning in earlier.get_json()["data"]["schedule_warnings"]
    }
    saved = client.post("/api/tasks", json=payload)
    assert saved.status_code == 201
    assert saved.get_json()["data"]["schedule_warnings"] == found
    assert all(w["title"] != "First" for w in client.post(
        f"/api/tasks/{first['id']}/check", json=task("First", start_time="10:00", end_time="11:00"),
    ).get_json()["data"]["schedule_warnings"])
    touching = client.post("/api/tasks/check", json=task("Later", start_time="11:30", end_time="12:00"))
    assert touching.get_json()["data"]["schedule_warnings"] == []


def test_date_only_ranges_all_day_holidays_and_inactive_records(setup):
    _, client = setup
    assert client.post("/api/tasks", json=task("Date only", start_date="2027-01-04", due_date="2027-01-06")).status_code == 201
    assert client.post("/api/tasks", json=task("Cancelled", status="cancelled", start_time="09:00", end_time="10:00")).status_code == 201
    assert client.post("/api/calendar/events", json={
        "title": "All day", "date": "2027-01-05",
    }).status_code == 201
    assert client.post("/api/calendar/holidays", json={
        "name": "Holiday", "date": "2027-01-05", "country": "Exampleland", "source": "Calendar",
    }).status_code == 201
    result = client.post("/api/tasks/check", json=task("Timed", start_time="09:00", end_time="10:00")).get_json()["data"]
    assert {(item["type"], item["title"]) for item in result["schedule_warnings"]} == {
        ("task", "Date only"), ("event", "All day"),
    }
    assert [(item["type"], item["title"]) for item in result["time_away_warnings"]] == [("holiday", "Holiday")]
    inactive = client.post("/api/tasks/check", json=task("Cancelled", status="cancelled"))
    assert inactive.get_json()["data"] == {"schedule_warnings": []}


def test_timed_task_calendar_planner_and_update(setup):
    app, client = setup
    payload = task("Scheduled", start_date="2027-01-05", due_date="", start_time="10:00", end_time="11:00")
    response = client.post("/api/tasks", json=payload)
    saved = response.get_json()["data"]["task"]
    assert (saved["start_time"], saved["end_time"]) == ("10:00", "11:00")
    events = client.get("/api/calendar?start_date=2027-01-05&end_date=2027-01-05").get_json()["data"]["events"]
    entry = next(item for item in events if item["source"] == "task")
    assert (entry["date"], entry["start_time"], entry["end_time"]) == ("2027-01-05", "10:00", "11:00")
    assert entry["kind"] == "task_scheduled"
    with app.app_context():
        snapshot = _state_snapshot(get_state())
        constraints = _day_constraints(snapshot, date(2027, 1, 5))
        eligible, blocked = _eligible_tasks(snapshot, date(2027, 1, 5))
    assert any(item["start"] == 600 and item["end"] == 660 for item in constraints["busy_intervals"])
    assert not eligible and blocked[0]["task_id"] == saved["id"]
    updated = client.put(f"/api/tasks/{saved['id']}", json={**payload, "title": "Updated"})
    assert updated.get_json()["data"]["task"]["start_time"] == "10:00"
    assert updated.get_json()["data"]["schedule_warnings"] == []
