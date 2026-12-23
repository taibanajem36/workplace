from app import create_app
from app.state import get_state


def overview(client, start="2027-01-05", end="2027-01-05"):
    response = client.get(f"/api/planner?start_date={start}&end_date={end}")
    assert response.status_code == 200
    return response.get_json()["data"]["task_conflicts"]


def test_planner_shows_current_task_conflicts_within_view_and_refreshes():
    app = create_app({"TESTING": True})
    client = app.test_client()
    assert client.put("/api/profile", json={"country": "Exampleland"}).status_code == 200
    def create_task(title, **kwargs):
        response = client.post("/api/tasks", json={"title": title, **kwargs})
        assert response.status_code == 201
        return response.get_json()["data"]["task"]

    a = create_task("First", start_date="2027-01-05", start_time="10:00", end_time="11:00")
    b = create_task("Second", due_date="2027-01-05", start_time="10:30", end_time="11:30")
    create_task("Cancelled", due_date="2027-01-05", status="cancelled")
    create_task("No conflict", due_date="2027-01-06")
    event = client.post("/api/calendar/events", json={
        "title": "Call", "date": "2027-01-05", "start_time": "10:15", "end_time": "10:45",
    }).get_json()["data"]["event"]
    client.post("/api/calendar/leave", json={
        "leave_type": "other_day_off", "start_date": "2027-01-05",
        "end_date": "2027-01-05", "description": "Time off", "status": "planned",
    })
    client.post("/api/calendar/holidays", json={
        "name": "Holiday", "date": "2027-01-05",
        "country": "Exampleland", "source": "Official calendar",
    })
    conflicts = {item["task_id"]: item for item in overview(client)}
    assert set(conflicts) == {a["id"], b["id"]}
    assert {(c["type"], c["title"]) for c in conflicts[a["id"]]["conflicts"]} == {
        ("task", "Second"), ("event", "Call"), ("leave", "Time off"), ("holiday", "Holiday"),
    }
    assert all(c["source"] == "task" for c in conflicts[a["id"]]["conflicts"])
    assert overview(client, "2027-01-06", "2027-01-06") == []
    assert client.delete(f"/api/calendar/events/{event['id']}").status_code == 200
    assert ("event", "Call") not in {
        (c["type"], c["title"]) for c in overview(client)[0]["conflicts"]
    }
    with app.app_context():
        get_state().leave_records.clear()
        get_state().public_holidays.clear()
    updated = client.put(f"/api/tasks/{b['id']}", json={
        "title": "Second", "due_date": "2027-01-05", "start_time": "11:00", "end_time": "12:00",
    })
    assert updated.status_code == 200
    assert overview(client) == []


def test_planner_includes_conflicts_for_approved_task_blocks_without_task_dates():
    app = create_app({"TESTING": True})
    client = app.test_client()
    task = client.post("/api/tasks", json={"title": "Planned work"}).get_json()["data"]["task"]
    with app.app_context():
        get_state().planner_entries["entry"] = {
            "id": "entry", "title": "Planned work", "kind": "task",
            "task_id": task["id"], "date": "2027-01-05", "start_time": "09:00",
            "end_time": "10:00", "duration_minutes": 60,
        }
    assert overview(client) == []
    client.post("/api/meetings", json={
        "title": "Team meeting", "date": "2027-01-05", "start_time": "09:30", "end_time": "10:30",
    })
    found = overview(client)
    assert len(found) == 1
    assert found[0]["task_title"] == "Planned work"
    assert [(c["source"], c["type"], c["title"]) for c in found[0]["conflicts"]] == [
        ("planner", "meeting", "Team meeting"),
    ]


def test_planner_filters_by_conflict_dates_and_ignores_own_block():
    app = create_app({"TESTING": True})
    client = app.test_client()
    task = client.post("/api/tasks", json={
        "title": "Long task", "start_date": "2027-01-01", "due_date": "2027-01-10",
    }).get_json()["data"]["task"]
    client.post("/api/calendar/events", json={"title": "Later event", "date": "2027-01-08"})
    with app.app_context():
        get_state().planner_entries["own"] = {
            "id": "own", "title": "Long task", "kind": "task", "task_id": task["id"],
            "date": "2027-01-05", "start_time": "09:00", "end_time": "10:00",
            "duration_minutes": 60,
        }
    assert overview(client, "2027-01-05", "2027-01-05") == []
    assert overview(client, "2027-01-04", "2027-01-10")[0]["conflicts"][0]["title"] == "Later event"
    assert overview(client, "2027-01-01", "2027-01-31")[0]["task_title"] == "Long task"
