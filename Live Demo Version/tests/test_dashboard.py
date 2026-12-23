from datetime import date, timedelta

from app import create_app
from app.state import get_state


def task_payload(title, **overrides):
    task = {
        "title": title,
        "description": "",
        "notes": "",
        "status": "not_started",
        "priority": "medium",
        "task_type": "other",
        "energy_level": "medium",
        "start_date": "",
        "due_date": "",
        "estimated_duration_minutes": "",
        "actual_duration_minutes": "",
    }
    task.update(overrides)
    return task


def test_empty_dashboard_has_no_fake_counts_or_ai_claims():
    client = create_app({"TESTING": True}).test_client()

    response = client.get("/api/dashboard")
    dashboard = response.get_json()["data"]

    assert response.status_code == 200
    assert dashboard["task_summary"] == {
        "total": 0,
        "completed": 0,
        "pending": 0,
        "cancelled": 0,
        "overdue": 0,
        "high_priority": 0,
    }
    assert dashboard["focus_tasks"] == []
    assert dashboard["weekly_progress"]["percent"] is None
    assert dashboard["morning_pulse"]["source"] == "rules_based"
    assert dashboard["recommendations_source"] == "rules_based"


def test_dashboard_summaries_and_focus_use_actual_task_records():
    app = create_app({"TESTING": True})
    client = app.test_client()
    today = date.today()
    client.put(
        "/api/profile",
        json={
            "full_name": "Maya Haddad",
            "job_title": "",
            "department": "",
            "work_email": "",
            "country": "",
            "timezone": "",
            "preferred_language": "en",
            "working_days": [],
            "work_start": "",
            "work_end": "",
        },
    )
    overdue = client.post(
        "/api/tasks",
        json=task_payload(
            "Submit urgent briefing",
            priority="critical",
            due_date=(today - timedelta(days=1)).isoformat(),
        ),
    ).get_json()["data"]["task"]
    client.post(
        "/api/tasks",
        json=task_payload(
            "Review completed notes",
            status="completed",
            due_date=today.isoformat(),
        ),
    )
    client.post(
        "/api/tasks",
        json=task_payload("Withdrawn request", status="cancelled"),
    )

    dashboard = client.get("/api/dashboard").get_json()["data"]

    assert dashboard["welcome"] == "Welcome back, Maya Haddad."
    assert dashboard["task_summary"] == {
        "total": 3,
        "completed": 1,
        "pending": 1,
        "cancelled": 1,
        "overdue": 1,
        "high_priority": 1,
    }
    assert dashboard["focus_tasks"][0]["id"] == overdue["id"]
    assert dashboard["focus_tasks"][0]["focus_reason"] == "Overdue"
    assert dashboard["morning_pulse"]["text"] == (
        "You have 1 active task, 1 overdue, and 0 due today."
    )


def test_dashboard_task_filters_update_summary_and_focus():
    client = create_app({"TESTING": True}).test_client()
    client.post("/api/tasks", json=task_payload("Important task", priority="high", status="in_progress"))
    client.post("/api/tasks", json=task_payload("Other task", priority="low", status="not_started"))
    dashboard = client.get("/api/dashboard?status=in_progress&priority=high").get_json()["data"]
    assert dashboard["task_summary"]["total"] == 1
    assert dashboard["task_summary"]["pending"] == 1
    assert [task["title"] for task in dashboard["focus_tasks"]] == ["Important task"]


def test_dashboard_reports_in_progress_percentages_separately_from_completion_rate():
    client = create_app({"TESTING": True}).test_client()
    client.post("/api/tasks", json=task_payload("First", status="in_progress", priority="high", completion_percent=40))
    client.post("/api/tasks", json=task_payload("Second", status="in_progress", priority="high", completion_percent=65))
    client.post("/api/tasks", json=task_payload("Not recorded", status="in_progress", priority="low"))
    client.post("/api/tasks", json=task_payload("Completed", status="completed"))

    dashboard = client.get("/api/dashboard?status=in_progress").get_json()["data"]
    assert dashboard["productivity"]["completion_rate"] == 0
    assert dashboard["productivity"]["in_progress_completion"] == {
        "average": 52.5, "recorded": 2, "total": 3,
    }
    filtered = client.get("/api/dashboard?status=in_progress&priority=low").get_json()["data"]
    assert filtered["productivity"]["in_progress_completion"] == {
        "average": None, "recorded": 0, "total": 1,
    }
    assert client.get("/api/dashboard?status=completed").get_json()["data"]["productivity"]["in_progress_completion"] == {
        "average": None, "recorded": 0, "total": 0,
    }


def test_dashboard_treats_zero_progress_as_recorded():
    client = create_app({"TESTING": True}).test_client()
    client.post("/api/tasks", json=task_payload("Started", status="in_progress", completion_percent=0))
    progress = client.get("/api/dashboard?status=in_progress").get_json()["data"]["productivity"]["in_progress_completion"]
    assert progress == {"average": 0.0, "recorded": 1, "total": 1}


def test_dashboard_alerts_and_analytics_use_session_records():
    app = create_app({"TESTING": True})
    client = app.test_client()
    today = date.today()
    deadline = (today - timedelta(days=2)).isoformat()
    on_time = client.post("/api/tasks", json=task_payload(
        "On time", status="completed", due_date=deadline,
        estimated_duration_minutes=30, actual_duration_minutes=50,
    )).get_json()["data"]["task"]
    late = client.post("/api/tasks", json=task_payload(
        "Late", status="completed", due_date=deadline,
        estimated_duration_minutes=60, actual_duration_minutes=40,
    )).get_json()["data"]["task"]
    client.post("/api/tasks", json=task_payload("Overdue", priority="high", due_date=deadline))
    client.post("/api/tasks", json=task_payload("Due today", due_date=today.isoformat()))
    client.post("/api/tasks", json=task_payload("Cancelled", status="cancelled", due_date=deadline))
    with app.app_context():
        state = get_state()
        state.tasks[on_time["id"]]["completed_at"] = f"{deadline}T12:00:00+00:00"
        state.tasks[late["id"]]["completed_at"] = f"{today.isoformat()}T12:00:00+00:00"
        state.meetings["meeting-1"] = {"title": "Review", "date": today.isoformat(), "start_time": "10:00", "status": "scheduled"}

    dashboard = client.get("/api/dashboard").get_json()["data"]
    assert dashboard["analytics"] == {
        "due_tasks": 3, "on_time_tasks": 1, "on_time_rate": 33,
        "tracked_tasks": 2, "average_variance_minutes": 0,
    }
    assert [{"type": alert["type"], "count": alert["count"]} for alert in dashboard["alerts"]] == [
        {"type": "overdue", "count": 1},
        {"type": "due_today", "count": 1},
        {"type": "meetings_today", "count": 1},
    ]
    filtered = client.get("/api/dashboard?priority=high").get_json()["data"]
    assert filtered["task_summary"]["total"] == 1
    assert filtered["alerts"] == dashboard["alerts"]
    assert filtered["analytics"]["on_time_rate"] == 0


def test_dashboard_alerts_include_actionable_record_details():
    app = create_app({"TESTING": True})
    client = app.test_client()
    today = date.today()
    task = client.post("/api/tasks", json=task_payload(
        "Prepare briefing", priority="high", due_date=(today - timedelta(days=1)).isoformat(),
    )).get_json()["data"]["task"]
    with app.app_context():
        get_state().meetings["meeting-1"] = {
            "id": "meeting-1", "title": "Team review", "date": today.isoformat(),
            "start_time": "10:00", "end_time": "11:00", "status": "scheduled",
        }

    alerts = {alert["type"]: alert for alert in client.get("/api/dashboard?priority=low").get_json()["data"]["alerts"]}
    assert alerts["overdue"]["items"][0] == {
        "id": task["id"], "title": "Prepare briefing", "date": task["due_date"],
        "priority": "high", "start_time": None, "end_time": None,
    }
    assert alerts["meetings_today"]["items"][0]["title"] == "Team review"
    assert alerts["meetings_today"]["items"][0]["start_time"] == "10:00"
    assert alerts["meetings_today"]["items"][0]["end_time"] == "11:00"


def test_dashboard_reads_future_shared_calendar_meeting_and_planner_records():
    app = create_app({"TESTING": True})
    client = app.test_client()
    today = date.today()
    future = (today + timedelta(days=4)).isoformat()

    with app.app_context():
        state = get_state()
        state.meetings["meeting-1"] = {
            "title": "Planning check-in",
            "date": future,
            "start_time": "10:00",
            "status": "scheduled",
        }
        state.planner_entries["plan-1"] = {
            "title": "Prepare quarterly update",
            "date": today.isoformat(),
            "start_time": "09:00",
        }
        state.public_holidays["holiday-1"] = {
            "title": "Public holiday",
            "date": future,
            "source": "User-provided",
        }
        state.leave_records["leave-1"] = {
            "title": "Annual leave",
            "start_date": future,
            "status": "approved",
        }

    dashboard = client.get("/api/dashboard").get_json()["data"]

    assert dashboard["upcoming_meetings"][0]["title"] == "Planning check-in"
    assert dashboard["today_schedule"][0]["title"] == "Prepare quarterly update"
    assert dashboard["upcoming_holidays"][0]["source"] == "User-provided"
    assert dashboard["upcoming_leave"][0]["title"] == "Annual leave"
