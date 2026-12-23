from datetime import date, timedelta

from app import create_app
from app.services.groq_service import GroqServiceError, generate_productivity_insights
from app.services.productivity_service import (
    productivity_insight_context,
    productivity_summary,
)


def _task_payload(title, **overrides):
    payload = {
        "title": title,
        "description": "",
        "notes": "",
        "status": "not_started",
        "priority": "medium",
        "task_type": "other",
        "energy_level": "medium",
        "dependencies": [],
        "operational_activity_id": None,
        "start_date": None,
        "due_date": None,
        "estimated_duration_minutes": None,
        "actual_duration_minutes": None,
    }
    payload.update(overrides)
    return payload


def _goal_payload(**overrides):
    payload = {
        "title": "Finish weekly priorities",
        "description": "Complete the highest-priority work first.",
        "metric": "completed_tasks",
        "period": "weekly",
        "target_value": 3,
    }
    payload.update(overrides)
    return payload


def _meeting_payload(title, status, start_time, end_time):
    return {
        "title": title,
        "date": date.today().isoformat(),
        "start_time": start_time,
        "end_time": end_time,
        "location": "",
        "participants": [],
        "description": "",
        "agenda": "",
        "preparation_notes": "",
        "related_task_ids": [],
        "follow_up_actions": [],
        "status": status,
    }


def test_productivity_summary_and_trends_use_current_task_records():
    client = create_app({"TESTING": True}).test_client()
    today = date.today()
    active = client.post(
        "/api/tasks",
        json=_task_payload(
            "Overdue assignment",
            status="in_progress",
            priority="high",
            due_date=(today - timedelta(days=1)).isoformat(),
            estimated_duration_minutes=40,
            actual_duration_minutes=70,
        ),
    )
    completed = client.post(
        "/api/tasks",
        json=_task_payload(
            "Completed report",
            status="completed",
            estimated_duration_minutes=60,
            actual_duration_minutes=90,
        ),
    )
    assert active.status_code == 201
    assert completed.status_code == 201

    summary_response = client.get("/api/productivity/summary")
    assert summary_response.status_code == 200
    summary = summary_response.get_json()["data"]["summary"]
    assert summary["task_counts"] == {
        "total": 2,
        "completed": 1,
        "pending": 1,
        "overdue": 1,
        "high_priority": 1,
        "cancelled": 0,
    }
    assert summary["completion_rate"] == 50
    assert summary["achievements"]["completed_this_week"] == 1
    assert summary["achievements"]["completed_this_month"] == 1
    assert summary["duration_tracking"] == {
        "sample_count": 2,
        "average_estimated_minutes": 50,
        "average_actual_minutes": 80,
        "average_variance_minutes": 30,
    }
    assert summary["workload"]["due_next_seven_days"] == 0

    trend_response = client.get("/api/productivity/reports?period=weekly&periods=1")
    assert trend_response.status_code == 200
    trend = trend_response.get_json()["data"]["trend"]
    assert len(trend["periods"]) == 1
    assert trend["periods"][0]["start_date"] == (
        today - timedelta(days=today.weekday())
    ).isoformat()
    assert trend["periods"][0]["completed_tasks"] == 1
    assert trend["periods"][0]["tracked_minutes"] == 90


def test_productivity_summary_includes_upcoming_meeting_distribution():
    app = create_app({"TESTING": True})
    client = app.test_client()
    meetings = [
        _meeting_payload("Scheduled review", "scheduled", "09:00", "10:30"),
        _meeting_payload("Rescheduled planning", "rescheduled", "11:00", "11:30"),
        _meeting_payload("Cancelled call", "cancelled", "12:00", "14:00"),
    ]
    for payload in meetings:
        assert client.post("/api/meetings", json=payload).status_code == 201

    summary = client.get("/api/productivity/summary").get_json()["data"]["summary"]
    workload = summary["workload"]
    assert workload["scheduled_meetings_next_seven_days"] == 2
    assert workload["meeting_minutes_next_seven_days"] == 120
    assert workload["meeting_counts_by_day"] == [
        {
            "date": date.today().isoformat(),
            "meeting_count": 2,
            "meeting_minutes": 120,
        }
    ]

    with app.app_context():
        context = productivity_insight_context()
    assert f"2 scheduled meeting(s) are recorded for {date.today().isoformat()}." in context[
        "evidence_facts"
    ]
    assert all("Scheduled review" not in fact for fact in context["evidence_facts"])


def test_productivity_empty_state_and_report_query_validation():
    client = create_app({"TESTING": True}).test_client()
    summary = client.get("/api/productivity/summary").get_json()["data"]["summary"]
    assert summary["task_counts"]["total"] == 0
    assert summary["completion_rate"] is None
    assert summary["duration_tracking"]["sample_count"] == 0
    assert summary["goals"] == []

    assert client.get("/api/productivity/reports?period=daily").status_code == 400
    assert client.get("/api/productivity/reports?periods=13").status_code == 400
    assert client.get("/api/productivity/reports?periods=invalid").status_code == 400


def test_productivity_goal_crud_and_validation():
    client = create_app({"TESTING": True}).test_client()
    created = client.post("/api/productivity/goals", json=_goal_payload())
    assert created.status_code == 201
    goal = created.get_json()["data"]["goal"]
    assert goal["current_value"] == 0
    assert goal["progress_percent"] == 0
    assert goal["period_start"] <= date.today().isoformat() <= goal["period_end"]

    invalid_payloads = [
        _goal_payload(target_value=0),
        _goal_payload(target_value="3"),
        {**_goal_payload(), "unexpected": True},
        _goal_payload(metric="meeting_count"),
    ]
    for payload in invalid_payloads:
        assert client.post("/api/productivity/goals", json=payload).status_code == 400

    updated = client.put(
        f"/api/productivity/goals/{goal['id']}",
        json=_goal_payload(
            title="Track completed work",
            metric="tracked_minutes",
            period="monthly",
            target_value=240,
        ),
    )
    assert updated.status_code == 200
    assert updated.get_json()["data"]["goal"]["metric"] == "tracked_minutes"
    assert client.get("/api/productivity/goals").get_json()["data"]["goals"][0][
        "title"
    ] == "Track completed work"
    assert client.delete(f"/api/productivity/goals/{goal['id']}").status_code == 200
    assert client.delete(f"/api/productivity/goals/{goal['id']}").status_code == 404
    assert client.put(
        "/api/productivity/goals/missing",
        json=_goal_payload(),
    ).status_code == 404


def test_productivity_goal_progress_reflects_completed_tasks():
    client = create_app({"TESTING": True}).test_client()
    completed = client.post(
        "/api/tasks",
        json=_task_payload(
            "Completed task",
            status="completed",
            actual_duration_minutes=75,
        ),
    )
    assert completed.status_code == 201
    goal = client.post(
        "/api/productivity/goals",
        json=_goal_payload(target_value=2),
    ).get_json()["data"]["goal"]
    time_goal = client.post(
        "/api/productivity/goals",
        json=_goal_payload(
            title="Track focus time",
            metric="tracked_minutes",
            target_value=150,
        ),
    ).get_json()["data"]["goal"]
    assert goal["current_value"] == 1
    assert goal["progress_percent"] == 50
    assert time_goal["current_value"] == 75
    assert time_goal["remaining_value"] == 75


def test_dated_goal_crud_validation_and_insight_privacy():
    app = create_app({"TESTING": True})
    client = app.test_client()
    payload = {
        "title": "Private goal",
        "description": "Private description",
        "target_date": "2027-01-15",
        "priority": "high",
        "category": "project",
        "status": "not_started",
    }
    created = client.post("/api/productivity/goals", json=payload)
    assert created.status_code == 201
    goal = created.get_json()["data"]["goal"]
    assert all(goal[key] == value for key, value in payload.items())
    assert "progress_percent" not in goal
    updated = {**payload, "status": "completed", "category": "operational"}
    assert client.put(f"/api/productivity/goals/{goal['id']}", json=updated).status_code == 200
    assert client.get("/api/productivity/summary").get_json()["data"]["summary"]["goals"][0]["status"] == "completed"
    for field, value in [
        ("target_date", "2027-02-30"), ("target_date", ""),
        ("priority", "urgent"), ("category", "unknown"), ("status", "unknown"),
    ]:
        assert client.post("/api/productivity/goals", json={**payload, field: value}).status_code == 400
    assert client.post("/api/productivity/goals", json={**payload, "metric": "completed_tasks"}).status_code == 400
    with app.app_context():
        context = productivity_insight_context()
    assert context["goals"] == [{
        "target_date": "2027-01-15", "priority": "high",
        "category": "operational", "status": "completed",
    }]
    assert "Private goal" not in str(context)
    assert "Private description" not in str(context)
    assert client.delete(f"/api/productivity/goals/{goal['id']}").status_code == 200


def test_productivity_completion_dates_respect_employee_timezone(monkeypatch):
    app = create_app({"TESTING": True})
    client = app.test_client()
    created = client.post(
        "/api/tasks",
        json=_task_payload("Timezone boundary task", status="completed"),
    )
    assert created.status_code == 201
    with app.app_context():
        state = app.extensions["application_state"]
        state.profile["timezone"] = "Asia/Dubai"
        state.tasks[created.get_json()["data"]["task"]["id"]][
            "completed_at"
        ] = "2026-02-28T22:30:00+00:00"
        monkeypatch.setattr(
            "app.services.productivity_service._today",
            lambda timezone_name: date(2026, 3, 1),
        )
        summary = productivity_summary()
    assert summary["achievements"]["completed_this_month"] == 1


def test_productivity_insights_require_matching_session_evidence(monkeypatch):
    context = {
        "evidence_facts": ["2 active tasks are overdue."],
        "task_counts": {"overdue": 2},
    }
    valid_response = {
        "insights": [
            {
                "category": "suggestion",
                "title": "Review overdue work",
                "detail": "Check the two overdue tasks and adjust their due dates if needed.",
                "evidence": "2 active tasks are overdue.",
            }
        ],
    }
    monkeypatch.setattr(
        "app.services.groq_service._request_json",
        lambda messages: valid_response,
    )
    result = generate_productivity_insights(context, "en")
    assert result.insights[0].evidence == context["evidence_facts"][0]

    invalid_response = {
        **valid_response,
        "insights": [
            {
                **valid_response["insights"][0],
                "evidence": "A task is overdue.",
            }
        ],
    }
    monkeypatch.setattr(
        "app.services.groq_service._request_json",
        lambda messages: invalid_response,
    )
    try:
        generate_productivity_insights(context, "en")
    except GroqServiceError as error:
        assert error.code == "invalid_ai_response"
    else:
        raise AssertionError("Mismatched AI evidence must be rejected.")
