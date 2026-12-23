from datetime import date

from app import create_app
from app.services.groq_service import PlannerAIResponse, PlanTaskChoice
from app.state import get_state


def setup_proposal(monkeypatch):
    client = create_app({"TESTING": True}).test_client()
    day = date.today().isoformat()
    assert client.put("/api/profile", json={
        "country": "Exampleland",
        "working_days": ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
        "work_start": "09:00", "work_end": "17:00",
    }).status_code == 200
    tasks = [
        client.post("/api/tasks", json={"title": name, "estimated_duration_minutes": 60}).get_json()["data"]["task"]
        for name in ("First task", "Second task")
    ]
    monkeypatch.setattr(
        "app.services.planning_service.propose_task_order",
        lambda context: PlannerAIResponse(
            summary="Review",
            tasks=[PlanTaskChoice(task_id=task["id"], duration_minutes=60) for task in tasks],
        ),
    )
    proposal = client.post("/api/planner/proposals", json={"date": day}).get_json()["data"]["proposal"]
    return client, day, proposal


def test_preview_shows_proposal_task_conflict_without_mutation(monkeypatch):
    client, day, proposal = setup_proposal(monkeypatch)
    first, second = proposal["blocks"]
    url = f"/api/planner/proposals/{proposal['id']}/check"
    response = client.post(url, json={
        "block_id": first["id"], "start_time": second["start_time"], "duration_minutes": 60,
    })
    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["validation_error"]["code"] == "schedule_conflict"
    assert any(
        item["block_title"] == "First task" and item["title"] == "Second task"
        and item["type"] == "proposal" for item in data["conflicts"]
    )
    assert client.get("/api/planner").get_json()["data"]["proposal"]["blocks"] == proposal["blocks"]
    assert client.get("/api/planner").get_json()["data"]["entries"] == []


def test_preview_shows_meeting_buffer_task_date_and_swap(monkeypatch):
    client, day, proposal = setup_proposal(monkeypatch)
    first, second = proposal["blocks"]
    client.post("/api/meetings", json={
        "title": "Design meeting", "date": day, "start_time": "13:00", "end_time": "14:00",
    })
    client.post("/api/tasks", json={"title": "Date-only work", "due_date": day})
    url = f"/api/planner/proposals/{proposal['id']}/check"
    response = client.post(url, json={
        "block_id": first["id"], "start_time": "12:00", "duration_minutes": 50,
    })
    data = response.get_json()["data"]
    assert data["validation_error"]["code"] == "schedule_conflict"
    assert ("meeting", "Design meeting") in {(x["type"], x["title"]) for x in data["conflicts"]}
    assert ("task", "Date-only work") in {(x["type"], x["title"]) for x in data["conflicts"]}
    swap = client.post(url, json={"block_id": first["id"], "target_block_id": second["id"]})
    assert swap.status_code == 200
    assert swap.get_json()["data"]["validation_error"] is None


def test_preview_reports_holiday_and_rejects_bad_inputs(monkeypatch):
    client, day, proposal = setup_proposal(monkeypatch)
    client.post("/api/calendar/holidays", json={
        "name": "Public holiday", "date": day, "country": "Exampleland", "source": "Calendar",
    })
    url = f"/api/planner/proposals/{proposal['id']}/check"
    payload = {"block_id": proposal["blocks"][0]["id"], "start_time": "09:00", "duration_minutes": 60}
    data = client.post(url, json=payload).get_json()["data"]
    assert data["validation_error"]["code"] == "public_holiday"
    assert any(x["type"] == "holiday" and x["title"] == "Public holiday" for x in data["conflicts"])
    assert client.post(url, json={**payload, "duration_minutes": 181}).status_code == 400
    assert client.post(url, json={"block_id": "missing", "start_time": "09:00", "duration_minutes": 60}).status_code == 404


def test_preview_busy_items_boundaries_and_rejected_save(monkeypatch):
    client, day, proposal = setup_proposal(monkeypatch)
    first = proposal["blocks"][0]
    with client.application.app_context():
        state = get_state()
        state.calendar_events["event"] = {"title": "Review", "date": day, "start_time": "13:00", "end_time": "14:00"}
        state.planner_entries["entry"] = {"title": "Approved work", "date": day, "start_time": "13:15", "end_time": "14:15"}
        state.tasks["timed"] = {"id": "timed", "title": "Timed work", "status": "in_progress", "start_date": day, "start_time": "13:20", "end_time": "13:40"}
    url = f"/api/planner/proposals/{proposal['id']}/check"
    payload = {"block_id": first["id"], "start_time": "12:30", "duration_minutes": 60}
    data = client.post(url, json=payload).get_json()["data"]
    assert data["validation_error"]["code"] == "schedule_conflict"
    assert {("calendar event", "Review"), ("existing scheduled work", "Approved work"), ("timed task", "Timed work")} <= {
        (item["type"], item["title"]) for item in data["conflicts"]
    }
    rejected = client.put(f"/api/planner/proposals/{proposal['id']}/blocks/{first['id']}",
                          json={"start_time": "12:30", "duration_minutes": 60})
    assert rejected.status_code == 409
    assert client.get("/api/planner").get_json()["data"]["proposal"]["blocks"] == proposal["blocks"]
    boundary = client.post(url, json={**payload, "start_time": "12:00", "duration_minutes": 50}).get_json()["data"]
    assert not any(item["title"] == "Review" for item in boundary["conflicts"])


def test_preview_swap_and_stale_leave(monkeypatch):
    client, day, proposal = setup_proposal(monkeypatch)
    first, second = proposal["blocks"]
    client.post("/api/calendar/events", json={"title": "New event", "date": day, "start_time": first["start_time"], "end_time": first["end_time"]})
    url = f"/api/planner/proposals/{proposal['id']}/check"
    swap = client.post(url, json={"block_id": first["id"], "target_block_id": second["id"]}).get_json()["data"]
    assert any(item["block_title"] == "Second task" and item["title"] == "New event" for item in swap["conflicts"])
    assert client.post(f"/api/planner/proposals/{proposal['id']}/swap",
                       json={"block_id": first["id"], "target_block_id": second["id"]}).status_code == 409
    client.post("/api/calendar/leave", json={"leave_type": "other_day_off", "start_date": day,
                "end_date": day, "description": "Time off", "status": "planned"})
    leave = client.post(url, json={"block_id": first["id"], "start_time": first["start_time"]}).get_json()["data"]
    assert leave["validation_error"]["code"] == "recorded_leave"
    assert any(item["type"] == "leave" and item["title"] == "Time off" for item in leave["conflicts"])
