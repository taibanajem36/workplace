from app import create_app
from app.services.groq_service import PlannerAIResponse, PlanTaskChoice
from app.state import get_state


def weekly_setup(monkeypatch):
    app = create_app({"TESTING": True})
    client = app.test_client()
    client.put("/api/profile", json={
        "working_days": ["monday", "tuesday", "wednesday", "thursday", "friday"],
        "work_start": "09:00", "work_end": "11:00",
    })
    for i in range(5):
        assert client.post("/api/tasks", json={
            "title": f"Task {i}", "estimated_duration_minutes": 120,
        }).status_code == 201
    with app.app_context():
        get_state().leave_records["leave"] = {
            "start_date": "2027-01-05", "end_date": "2027-01-05",
            "description": "Time off", "status": "approved",
        }
    monkeypatch.setattr(
        "app.services.weekly_planning_service.propose_task_order",
        lambda context: PlannerAIResponse(
            summary="Review",
            tasks=[PlanTaskChoice(task_id=t["task_id"], duration_minutes=120)
                   for t in context["eligible_tasks"]],
        ),
    )
    return app, client


def test_weekly_workdays_skip_leave_and_approve_atomically(monkeypatch):
    app, client = weekly_setup(monkeypatch)
    response = client.post("/api/planner/weekly-proposals", json={"date": "2027-01-02"})
    assert response.status_code == 201
    proposal = response.get_json()["data"]["proposal"]
    assert [day["date"] for day in proposal["days"]] == [
        "2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08",
    ]
    assert proposal["days"][1]["reason_code"] == "recorded_leave"
    assert len(proposal["blocks"]) == 4
    assert len({b["task_id"] for b in proposal["blocks"]}) == 4
    assert client.get("/api/planner?start_date=2027-01-04&end_date=2027-01-08").get_json()["data"]["proposal"]["id"] == proposal["id"]
    with app.app_context():
        get_state().meetings["new"] = {
            "date": "2027-01-08", "title": "New", "start_time": "09:30",
            "end_time": "10:00", "status": "scheduled",
        }
    denied = client.post(f"/api/planner/proposals/{proposal['id']}/approve", json={})
    assert denied.status_code == 409
    with app.app_context():
        assert get_state().planner_entries == {}
        get_state().meetings.clear()
    approved = client.post(f"/api/planner/proposals/{proposal['id']}/approve", json={})
    assert approved.status_code == 200
    assert len(approved.get_json()["data"]["entries"]) == 4


def test_weekly_ai_receives_full_period_and_respects_later_start(monkeypatch):
    app, client = weekly_setup(monkeypatch)
    with app.app_context():
        state = get_state()
        task = next(iter(state.tasks.values()))
        task["start_date"] = "2027-01-07"
        later_id = task["id"]
    captured = {}
    def fake(context):
        captured.update(context)
        return PlannerAIResponse(summary="Week", tasks=[
            PlanTaskChoice(task_id=item["task_id"], duration_minutes=120)
            for item in context["eligible_tasks"]
        ])
    monkeypatch.setattr("app.services.weekly_planning_service.propose_task_order", fake)
    response = client.post("/api/planner/weekly-proposals", json={"date": "2027-01-02"})
    assert response.status_code == 201
    proposal = response.get_json()["data"]["proposal"]
    assert captured["planning_period"] == "five_working_days"
    assert captured["available_minutes"] == 480
    assert next(t for t in captured["eligible_tasks"] if t["task_id"] == later_id)["start_date"] == "2027-01-07"
    assert all(b["date"] >= "2027-01-07" for b in proposal["blocks"] if b["task_id"] == later_id)


def test_weekly_edit_preview_and_later_stale_task(monkeypatch):
    app, client = weekly_setup(monkeypatch)
    proposal = client.post("/api/planner/weekly-proposals", json={"date": "2027-01-02"}).get_json()["data"]["proposal"]
    block = proposal["blocks"][1]
    base = f"/api/planner/proposals/{proposal['id']}"
    preview = client.post(f"{base}/check", json={"block_id": block["id"], "start_time": "09:15", "duration_minutes": 60})
    assert preview.get_json()["data"]["validation_error"] is None
    updated = client.put(f"{base}/blocks/{block['id']}", json={"start_time": "09:15", "duration_minutes": 60})
    assert updated.status_code == 200
    assert next(x for x in updated.get_json()["data"]["proposal"]["blocks"] if x["id"] == block["id"])["start_time"] == "09:15"
    other = proposal["blocks"][0]
    assert client.post(f"{base}/swap", json={"block_id": block["id"], "target_block_id": other["id"]}).status_code == 404
    with app.app_context():
        get_state().tasks[block["task_id"]]["start_date"] = "2027-01-09"
    assert client.post(f"{base}/approve", json={}).status_code == 409
    with app.app_context():
        assert not get_state().planner_entries


def test_weekly_all_leave_and_missing_hours(monkeypatch):
    app, client = weekly_setup(monkeypatch)
    with app.app_context():
        get_state().leave_records["leave"]["start_date"] = "2027-01-04"
        get_state().leave_records["leave"]["end_date"] = "2027-01-08"
    response = client.post("/api/planner/weekly-proposals", json={"date": "2027-01-02"})
    assert response.status_code == 201
    proposal = response.get_json()["data"]["proposal"]
    assert not proposal["blocks"]
    assert [day["reason_code"] for day in proposal["days"]] == ["recorded_leave"] * 5
    assert client.post(f"/api/planner/proposals/{proposal['id']}/approve", json={}).status_code == 400
    with app.app_context():
        get_state().profile["working_days"] = []
    assert client.post("/api/planner/weekly-proposals", json={"date": "2027-01-02"}).status_code == 400


def test_weekly_skips_holiday_full_day_and_already_scheduled_task(monkeypatch):
    app, client = weekly_setup(monkeypatch)
    with app.app_context():
        state = get_state()
        state.leave_records.clear()
        task = next(iter(state.tasks.values()))
        state.planner_entries["existing"] = {
            "id": "existing", "title": task["title"], "task_id": task["id"],
            "date": "2027-01-07", "start_time": "09:00", "end_time": "10:00",
        }
        state.calendar_events["all-day"] = {"title": "Closed", "date": "2027-01-06"}
        state.public_holidays["holiday"] = {"name": "Holiday", "date": "2027-01-05", "source": "Provided"}
    proposal = client.post("/api/planner/weekly-proposals", json={"date": "2027-01-02"}).get_json()["data"]["proposal"]
    assert proposal["days"][1]["reason_code"] == "public_holiday"
    assert proposal["days"][2]["reason_code"] == "no_time"
    assert task["id"] not in [block["task_id"] for block in proposal["blocks"]]


def test_weekly_rechecks_new_task_on_later_day(monkeypatch):
    app, client = weekly_setup(monkeypatch)
    proposal = client.post("/api/planner/weekly-proposals", json={"date": "2027-01-02"}).get_json()["data"]["proposal"]
    block = proposal["blocks"][0]
    with app.app_context():
        state = get_state()
        state.planner_entries["new"] = {
            "id": "new", "title": block["title"], "task_id": block["task_id"],
            "date": "2027-01-07", "start_time": "08:00", "end_time": "08:30",
        }
    response = client.post(f"/api/planner/proposals/{proposal['id']}/approve", json={})
    assert response.status_code == 409
    with app.app_context():
        assert set(get_state().planner_entries) == {"new"}


def test_weekly_ai_prompt_requests_all_five_working_days(monkeypatch):
    import json
    from app.services import groq_service

    captured = {}
    def fake_request(messages):
        captured["system"] = messages[0]["content"]
        captured["context"] = json.loads(messages[1]["content"])
        return {"summary": "Weekly plan", "tasks": []}
    monkeypatch.setattr(groq_service, "_request_json", fake_request)
    groq_service.propose_task_order({
        "language": "en", "planning_period": "five_working_days",
        "available_minutes": 480, "eligible_tasks": [], "daily_availability": [],
    })
    assert "five-working-day schedule" in captured["system"]
    assert "total across all available working days" in captured["system"]
    assert captured["context"]["available_minutes"] == 480
