from datetime import date, timedelta

import pytest

from app import create_app
from app import initial_records
from app.services.productivity_service import productivity_insight_context
from run import app


def test_entry_point_populates_connected_initial_records():
    client = app.test_client()
    tasks = client.get("/api/tasks").get_json()["data"]["tasks"]
    activities = client.get("/api/operational-plan").get_json()["data"]["activities"]
    meetings = client.get("/api/meetings").get_json()["data"]["meetings"]
    goals = client.get("/api/productivity/goals").get_json()["data"]["goals"]
    profile = client.get("/api/profile").get_json()["data"]["profile"]
    start = date.today()
    end = start + timedelta(days=10)
    calendar = client.get(
        f"/api/calendar?start_date={start.isoformat()}&end_date={end.isoformat()}"
    ).get_json()["data"]["events"]
    events = [entry for entry in calendar if entry["source"] == "calendar"]
    leave_start = start + timedelta(days=14)
    leave_end = start + timedelta(days=21)
    leave_calendar = client.get(
        f"/api/calendar?start_date={leave_start.isoformat()}&end_date={leave_end.isoformat()}"
    ).get_json()["data"]
    holidays = client.get("/api/calendar/holidays").get_json()["data"]["holidays"]

    assert (len(tasks), len(activities), len(meetings), len(events), len(goals)) == (
        8, 3, 4, 4, 2
    )
    assert profile["full_name"] == "Demo User"
    assert profile["annual_leave_entitlement_days"] == 25
    assert leave_calendar["leave_records"][0]["description"] == "Planned annual leave"
    assert leave_calendar["leave_balance"]["status"] == "configured"
    assert any(holiday["name"] == "Community Day" for holiday in holidays)
    assert any(holiday["name"] == "New Year" for holiday in holidays)
    assert all(
        "demo" not in record["title"].lower()
        for records in (tasks, activities, meetings, events)
        for record in records
    )
    activity_ids = {activity["id"] for activity in activities}
    task_ids = {task["id"] for task in tasks}
    assert sum(task["operational_activity_id"] in activity_ids for task in tasks) == 6
    assert all(set(meeting["related_task_ids"]) <= task_ids for meeting in meetings)
    assert all(meeting["related_task_ids"] for meeting in meetings)
    assert {task["status"] for task in tasks} >= {
        "not_started", "in_progress", "on_hold", "completed"
    }
    task_progress = {task["title"]: task["completion_percent"] for task in tasks}
    assert task_progress["Prepare service performance summary"] == 40
    assert task_progress["Review knowledge base articles"] == 65


@pytest.mark.parametrize(
    ("startup_date", "expected_new_year", "expected_community_day"),
    [
        (date(2026, 12, 11), "2027-01-01", "2027-01-07"),
        (date(2026, 12, 25), "2027-01-01", "2027-01-21"),
        (date(2030, 12, 11), "2031-01-01", "2031-01-02"),
        (date(2025, 12, 11), "2026-01-01", "2026-01-08"),
    ],
)
def test_demo_holidays_use_new_year_and_a_separate_working_day(
    monkeypatch, startup_date, expected_new_year, expected_community_day
):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return startup_date

    monkeypatch.setattr(initial_records, "date", FixedDate)
    demo = create_app({"TESTING": True})
    with demo.app_context():
        initial_records.load_initial_records()
    holidays = demo.test_client().get("/api/calendar/holidays").get_json()["data"]["holidays"]
    dates = {holiday["name"]: holiday["date"] for holiday in holidays}
    assert dates["New Year"] == expected_new_year
    assert dates["Community Day"] == expected_community_day
    assert date.fromisoformat(dates["Community Day"]).weekday() == 3


def test_demo_records_populate_new_dashboard_features():
    client = app.test_client()
    dashboard = client.get("/api/dashboard").get_json()["data"]
    alerts = {alert["type"]: alert["count"] for alert in dashboard["alerts"]}
    assert alerts["overdue"] >= 1
    assert alerts["due_today"] >= 1
    assert alerts["meetings_today"] >= 1
    assert dashboard["analytics"]["on_time_tasks"] >= 1
    assert dashboard["analytics"]["tracked_tasks"] >= 2
    filtered = client.get("/api/dashboard?priority=high").get_json()["data"]
    assert 0 < filtered["task_summary"]["total"] < dashboard["task_summary"]["total"]
    assert filtered["alerts"] == dashboard["alerts"]
    with app.app_context():
        facts = productivity_insight_context()["evidence_facts"]
    assert any("tasks are active" in fact for fact in facts)
    assert any("average estimated time" in fact for fact in facts)


def test_factory_still_creates_an_empty_workspace():
    client = create_app({"TESTING": True}).test_client()
    assert client.get("/api/tasks").get_json()["data"]["tasks"] == []
