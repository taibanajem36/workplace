from datetime import date, timedelta

from app import create_app
from app.services.assistant_context_service import build_relevant_context
from app.services.planning_service import _day_constraints, _state_snapshot
from app.state import get_state


def meeting_payload(**overrides):
    meeting = {
        "title": "Project review",
        "date": (date.today() + timedelta(days=1)).isoformat(),
        "start_time": "10:00",
        "end_time": "11:00",
        "location": "Online",
        "participants": ["Alex", "Sam"],
        "description": "Review the delivery status.",
        "agenda": "Discuss milestones and decisions.",
        "preparation_notes": "Bring the status update.",
        "related_task_ids": [],
        "follow_up_actions": ["Send the meeting notes"],
        "status": "scheduled",
    }
    meeting.update(overrides)
    return meeting


def test_meeting_crud_filtering_and_validation():
    app = create_app({"TESTING": True})
    client = app.test_client()

    created = client.post("/api/meetings", json=meeting_payload())
    assert created.status_code == 201
    meeting_id = created.get_json()["data"]["meeting"]["id"]

    listed = client.get("/api/meetings?search=milestones&status=scheduled")
    assert listed.status_code == 200
    assert listed.get_json()["data"]["meetings"][0]["agenda"] == (
        "Discuss milestones and decisions."
    )
    assert client.get("/api/meetings?status=unknown").status_code == 400
    assert client.post(
        "/api/meetings",
        json=meeting_payload(start_time="11:00", end_time="10:00"),
    ).status_code == 400

    updated = client.put(
        f"/api/meetings/{meeting_id}",
        json=meeting_payload(status="rescheduled", title="Updated review"),
    )
    assert updated.status_code == 200
    assert updated.get_json()["data"]["meeting"]["status"] == "rescheduled"
    assert client.delete(f"/api/meetings/{meeting_id}").status_code == 200
    assert client.delete(f"/api/meetings/{meeting_id}").status_code == 404


def test_meeting_conflicts_connect_to_shared_modules_and_convert_follow_up():
    app = create_app({"TESTING": True})
    client = app.test_client()
    meeting_date = (date.today() + timedelta(days=1)).isoformat()
    assert client.put(
        "/api/profile",
        json={
            "working_days": [
                "monday",
                "tuesday",
                "wednesday",
                "thursday",
                "friday",
                "saturday",
                "sunday",
            ],
            "work_start": "09:00",
            "work_end": "17:00",
        },
    ).status_code == 200
    task = client.post(
        "/api/tasks",
        json={
            "title": "Prepare the delivery update",
            "description": "",
            "notes": "",
            "status": "not_started",
            "priority": "high",
            "task_type": "project",
            "energy_level": "medium",
            "dependencies": [],
            "start_date": "",
            "due_date": "",
            "estimated_duration_minutes": None,
            "actual_duration_minutes": None,
        },
    ).get_json()["data"]["task"]
    event = client.post(
        "/api/calendar/events",
        json={
            "title": "Existing client call",
            "date": meeting_date,
            "start_time": "10:30",
            "end_time": "11:30",
        },
    )
    assert event.status_code == 201

    response = client.post(
        "/api/meetings",
        json=meeting_payload(
            date=meeting_date,
            related_task_ids=[task["id"]],
        ),
    )
    assert response.status_code == 201
    data = response.get_json()["data"]
    meeting = data["meeting"]
    assert data["conflicts"] == [
        {
            "type": "calendar_event",
            "date": meeting_date,
            "title": "Existing client call",
        }
    ]
    assert meeting["related_task_ids"] == [task["id"]]
    action = meeting["follow_up_actions"][0]

    with app.app_context():
        constraints = _day_constraints(
            _state_snapshot(get_state()),
            date.fromisoformat(meeting_date),
        )
    assert any(
        interval["start"] == 9 * 60 + 45
        and "Project review" in interval["title"]
        for interval in constraints["busy_intervals"]
    )

    calendar = client.get(
        f"/api/calendar?start_date={meeting_date}&end_date={meeting_date}"
    ).get_json()["data"]
    assert any(
        event["source"] == "meeting" and event["title"] == "Project review"
        for event in calendar["events"]
    )
    dashboard = client.get("/api/dashboard").get_json()["data"]
    assert any(
        item["title"] == "Project review" for item in dashboard["upcoming_meetings"]
    )

    with app.app_context():
        context = build_relevant_context("Help me prepare an agenda for my next meeting.")
    assert context["meetings"][0]["agenda"] == "Discuss milestones and decisions."
    assert context["meetings"][0]["preparation_notes"] == "Bring the status update."
    assert context["meetings"][0]["follow_up_actions"] == ["Send the meeting notes"]

    converted = client.post(
        f"/api/meetings/{meeting['id']}/follow-ups/{action['id']}/task"
    )
    assert converted.status_code == 201
    task_result = converted.get_json()["data"]["task"]
    assert task_result["title"] == "Send the meeting notes"
    assert task_result["task_type"] == "meeting_follow_up"
    assert task_result["due_date"] is None
    duplicate = client.post(
        f"/api/meetings/{meeting['id']}/follow-ups/{action['id']}/task"
    )
    assert duplicate.status_code == 409

    persisted = client.get("/api/meetings").get_json()["data"]["meetings"][0]
    assert persisted["follow_up_actions"][0]["task_id"] == task_result["id"]
    assert persisted["related_tasks"][0]["title"] == "Prepare the delivery update"
    edited = client.put(
        f"/api/meetings/{meeting['id']}",
        json=meeting_payload(
            date=meeting_date,
            related_task_ids=[task["id"]],
            follow_up_actions=["Confirm the delivery date"],
        ),
    )
    assert edited.status_code == 200
    preserved_actions = edited.get_json()["data"]["meeting"]["follow_up_actions"]
    preserved_by_title = {action["title"]: action for action in preserved_actions}
    assert preserved_by_title["Send the meeting notes"]["task_id"] == task_result["id"]
    assert "Confirm the delivery date" in preserved_by_title
