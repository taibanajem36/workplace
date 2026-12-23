from app import create_app
from app.state import get_state


def test_leave_conflicts_preview_and_save():
    app = create_app({"TESTING": True})
    client = app.test_client()
    with app.app_context():
        state = get_state()
        state.tasks.update({
            "task": {
                "title": "Normal priority task", "status": "in_progress",
                "start_date": "2032-03-01", "due_date": "2032-03-05",
            },
            "done": {
                "title": "Completed task", "status": "completed",
                "due_date": "2032-03-03",
            },
            "undated": {"title": "Undated task", "status": "not_started"},
            "other": {
                "title": "Different day", "status": "not_started",
                "due_date": "2032-03-06",
            },
        })
        state.meetings["meeting"] = {
            "title": "Team meeting", "status": "scheduled", "date": "2032-03-03",
            "start_time": "09:00", "end_time": "10:00",
        }
        state.calendar_events["event"] = {
            "title": "Appointment", "status": "scheduled", "date": "2032-03-02",
            "end_date": "2032-03-04",
        }
        state.planner_entries["entry"] = {
            "title": "Focus block", "status": "scheduled", "date": "2032-03-03",
            "start_time": "11:00", "end_time": "12:00",
        }

    payload = {
        "leave_type": "other_day_off", "start_date": "2032-03-03",
        "end_date": "2032-03-03", "description": "Day off", "status": "planned",
    }
    response = client.post("/api/calendar/leave/conflicts", json=payload)
    assert response.status_code == 200
    warnings = response.get_json()["data"]["schedule_warnings"]
    assert {(item["type"], item["title"]) for item in warnings} == {
        ("task", "Normal priority task"), ("meeting", "Team meeting"),
        ("event", "Appointment"), ("planner", "Focus block"),
    }
    assert all(item["start_date"] == "2032-03-03" for item in warnings)
    with app.app_context():
        assert not get_state().leave_records

    saved = client.post("/api/calendar/leave", json=payload)
    assert saved.status_code == 201
    saved_data = saved.get_json()["data"]
    assert saved_data["schedule_warnings"] == warnings
    leave_id = saved_data["leave"]["id"]
    updated = client.put(f"/api/calendar/leave/{leave_id}", json=payload)
    assert updated.status_code == 200
    assert updated.get_json()["data"]["schedule_warnings"] == warnings

    clear = {**payload, "start_date": "2032-03-10", "end_date": "2032-03-10"}
    assert client.post("/api/calendar/leave/conflicts", json=clear).get_json()["data"] == {
        "schedule_warnings": [],
    }
    invalid = {**payload, "end_date": "2032-03-02"}
    assert client.post("/api/calendar/leave/conflicts", json=invalid).status_code == 400
    with app.app_context():
        get_state().calendar_events["late"] = {
            "title": "New appointment", "status": "scheduled", "date": "2032-03-10",
        }
    changed = client.put(f"/api/calendar/leave/{leave_id}", json=clear)
    assert changed.status_code == 200
    assert [item["title"] for item in changed.get_json()["data"]["schedule_warnings"]] == [
        "New appointment",
    ]
    with app.app_context():
        assert len(get_state().leave_records) == 1
