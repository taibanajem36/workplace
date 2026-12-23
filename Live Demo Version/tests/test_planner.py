from datetime import date, timedelta

from app import create_app
from app.services.groq_service import PlanTaskChoice, PlannerAIResponse
from app.services import groq_service
from app.state import get_state
from app.routes import planner as planner_routes


def profile_for_today():
    weekday = (
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    )[date.today().weekday()]
    return {
        "working_days": [weekday],
        "work_start": "09:00",
        "work_end": "17:00",
        "timezone": "UTC",
        "preferred_language": "en",
    }


def task_payload(title, **overrides):
    task = {
        "title": title,
        "description": "Work based on verified information.",
        "notes": "",
        "status": "not_started",
        "priority": "high",
        "task_type": "operational",
        "energy_level": "medium",
        "dependencies": [],
        "start_date": "",
        "due_date": "",
        "estimated_duration_minutes": 60,
        "actual_duration_minutes": None,
    }
    task.update(overrides)
    return task


def configured_client(monkeypatch, app_config=None):
    config = {"TESTING": True}
    if app_config:
        config.update(app_config)
    app = create_app(config)
    client = app.test_client()
    assert client.put("/api/profile", json=profile_for_today()).status_code == 200
    return app, client


def plan_for(*task_ids):
    return PlannerAIResponse(
        summary="Focus on the highest-priority work and keep time available for breaks.",
        tasks=[
            PlanTaskChoice(task_id=task_id, duration_minutes=60)
            for task_id in task_ids
        ],
    )


def test_ai_plan_is_proposed_then_approved_and_respects_meeting_buffer(monkeypatch):
    app, client = configured_client(monkeypatch)
    task = client.post("/api/tasks", json=task_payload("Prepare service update"))
    task_id = task.get_json()["data"]["task"]["id"]
    with app.app_context():
        get_state().meetings["meeting-1"] = {
            "title": "Delivery check-in",
            "date": date.today().isoformat(),
            "start_time": "10:00",
            "end_time": "11:00",
            "status": "scheduled",
        }

    def fake_plan(context):
        assert context["available_minutes"] == 390
        assert context["busy_intervals"][0]["start"] == "09:45"
        assert context["busy_intervals"][0]["end"] == "11:15"
        return plan_for(task_id)

    monkeypatch.setattr("app.services.planning_service.propose_task_order", fake_plan)
    proposal_response = client.post(
        "/api/assistant/generate-plan",
        json={"date": date.today().isoformat()},
    )

    assert proposal_response.status_code == 201
    proposal = proposal_response.get_json()["data"]["proposal"]
    assert proposal["blocks"][0]["start_time"] == "11:15"
    assert proposal["blocks"][0]["task_id"] == task_id
    assert client.get("/api/planner").get_json()["data"]["entries"] == []

    approved = client.post(f"/api/planner/proposals/{proposal['id']}/approve")

    assert approved.status_code == 200
    entry = approved.get_json()["data"]["entries"][0]
    assert entry["start_time"] == "11:15"
    assert client.get("/api/planner").get_json()["data"]["entries"][0]["id"] == entry["id"]
    assert client.get(f"/api/planner/proposals/{proposal['id']}").status_code == 405


def test_planner_ai_prompt_uses_selected_language(monkeypatch):
    captured = {}

    def fake_request(messages):
        captured["messages"] = messages
        return {"summary": "ملخص", "tasks": []}

    monkeypatch.setattr(groq_service, "_request_json", fake_request)

    result = groq_service.propose_task_order({"language": "ar"})

    assert result.summary == "ملخص"
    assert "Write the summary in Arabic." in captured["messages"][0]["content"]


def test_plan_context_includes_the_profile_language(monkeypatch):
    app, client = configured_client(monkeypatch)
    profile = profile_for_today()
    profile["preferred_language"] = "ar"
    assert client.put("/api/profile", json=profile).status_code == 200
    client.post("/api/tasks", json=task_payload("Prepare a work update"))
    captured = {}

    def fake_plan(context):
        captured.update(context)
        return PlannerAIResponse(summary="ملخص", tasks=[])

    monkeypatch.setattr("app.services.planning_service.propose_task_order", fake_plan)
    response = client.post(
        "/api/assistant/generate-plan",
        json={"date": date.today().isoformat()},
    )

    assert response.status_code == 201
    assert captured["language"] == "ar"


def test_planner_requires_work_hours_workdays_and_active_tasks():
    client = create_app({"TESTING": True}).test_client()
    response = client.post("/api/assistant/generate-plan", json={"date": date.today().isoformat()})

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "working_hours_required"


def test_planner_blocks_nonworking_days_public_holidays_and_leave(monkeypatch):
    app, client = configured_client(monkeypatch)
    client.post("/api/tasks", json=task_payload("Complete briefing"))
    with app.app_context():
        state = get_state()
        state.public_holidays["holiday-1"] = {
            "title": "Recorded holiday",
            "date": date.today().isoformat(),
            "source": "User-provided",
        }

    holiday_response = client.post(
        "/api/assistant/generate-plan",
        json={"date": date.today().isoformat()},
    )
    assert holiday_response.status_code == 400
    assert holiday_response.get_json()["error"]["code"] == "public_holiday"

    with app.app_context():
        state = get_state()
        state.public_holidays.clear()
        state.leave_records["leave-1"] = {
            "title": "Annual leave",
            "start_date": date.today().isoformat(),
            "end_date": date.today().isoformat(),
            "status": "approved",
        }
    leave_response = client.post(
        "/api/assistant/generate-plan",
        json={"date": date.today().isoformat()},
    )
    assert leave_response.status_code == 400
    assert leave_response.get_json()["error"]["code"] == "recorded_leave"


def test_planner_rejects_unknown_ai_task_references(monkeypatch):
    app, client = configured_client(monkeypatch)
    client.post("/api/tasks", json=task_payload("Prepare update"))
    monkeypatch.setattr(
        "app.services.planning_service.propose_task_order",
        lambda context: plan_for("not-an-actual-task"),
    )

    response = client.post(
        "/api/assistant/generate-plan",
        json={"date": date.today().isoformat()},
    )

    assert response.status_code == 502
    assert response.get_json()["error"]["code"] == "invalid_ai_schedule"
    assert client.get("/api/planner").get_json()["data"]["proposal"] is None


def test_dependency_validation_blocks_cycles_and_dependent_task_deletion():
    client = create_app({"TESTING": True}).test_client()
    prerequisite = client.post(
        "/api/tasks",
        json=task_payload("Prepare source data"),
    ).get_json()["data"]["task"]
    dependent = client.post(
        "/api/tasks",
        json=task_payload(
            "Draft the report",
            dependencies=[prerequisite["id"]],
        ),
    ).get_json()["data"]["task"]

    cycle = client.put(
        f"/api/tasks/{prerequisite['id']}",
        json=task_payload(
            "Prepare source data",
            dependencies=[dependent["id"]],
        ),
    )
    deletion = client.delete(f"/api/tasks/{prerequisite['id']}")

    assert dependent["dependencies"] == [prerequisite["id"]]
    assert cycle.status_code == 400
    assert deletion.status_code == 409
    assert deletion.get_json()["error"]["code"] == "task_has_dependencies"


def test_planner_does_not_schedule_a_task_until_its_dependency_is_complete(monkeypatch):
    app, client = configured_client(monkeypatch)
    prerequisite = client.post(
        "/api/tasks",
        json=task_payload("Prepare source data"),
    ).get_json()["data"]["task"]
    dependent = client.post(
        "/api/tasks",
        json=task_payload("Draft the report", dependencies=[prerequisite["id"]]),
    ).get_json()["data"]["task"]

    def fake_plan(context):
        assert [task["task_id"] for task in context["eligible_tasks"]] == [
            prerequisite["id"]
        ]
        return plan_for(prerequisite["id"])

    monkeypatch.setattr("app.services.planning_service.propose_task_order", fake_plan)
    response = client.post(
        "/api/assistant/generate-plan",
        json={"date": date.today().isoformat()},
    )
    proposal = response.get_json()["data"]["proposal"]

    assert response.status_code == 201
    assert proposal["blocks"][0]["task_id"] == prerequisite["id"]
    assert proposal["unscheduled_tasks"][0]["task_id"] == dependent["id"]
    assert "Waiting for: Prepare source data" in proposal["unscheduled_tasks"][0]["reason"]


def test_proposal_time_edit_rejects_overlaps_and_discard_clears_proposal(monkeypatch):
    _, client = configured_client(monkeypatch)
    tasks = [
        client.post("/api/tasks", json=task_payload(f"Task {index}")).get_json()["data"]["task"]
        for index in range(2)
    ]
    monkeypatch.setattr(
        "app.services.planning_service.propose_task_order",
        lambda context: plan_for(*(task["id"] for task in tasks)),
    )
    proposal = client.post(
        "/api/planner/proposals",
        json={"date": date.today().isoformat()},
    ).get_json()["data"]["proposal"]
    first, second = proposal["blocks"]

    conflict = client.put(
        f"/api/planner/proposals/{proposal['id']}/blocks/{first['id']}",
        json={"start_time": second["start_time"]},
    )
    discarded = client.delete(f"/api/planner/proposals/{proposal['id']}")

    assert conflict.status_code == 409
    assert conflict.get_json()["error"]["code"] == "schedule_conflict"
    assert discarded.status_code == 200
    assert client.get("/api/planner").get_json()["data"]["proposal"] is None


def test_planner_adds_breaks_after_long_focus_and_rejects_invalid_ranges(monkeypatch):
    _, client = configured_client(monkeypatch)
    tasks = [
        client.post("/api/tasks", json=task_payload(f"Task {index}")).get_json()["data"]["task"]
        for index in range(3)
    ]
    monkeypatch.setattr(
        "app.services.planning_service.propose_task_order",
        lambda context: plan_for(*(task["id"] for task in tasks)),
    )

    proposal = client.post(
        "/api/assistant/generate-plan",
        json={"date": date.today().isoformat()},
    ).get_json()["data"]["proposal"]
    schedule = client.get(
        f"/api/planner?start_date={date.today().isoformat()}&end_date={date.today().isoformat()}"
    )
    invalid_range = client.get(
        f"/api/planner?start_date={date.today().isoformat()}&end_date="
        f"{(date.today() + timedelta(days=31)).isoformat()}"
    )

    assert [block["kind"] for block in proposal["blocks"]] == [
        "task",
        "task",
        "break",
        "task",
    ]
    assert proposal["blocks"][2]["duration_minutes"] == 15
    assert schedule.status_code == 200
    assert schedule.get_json()["data"]["proposal"]["id"] == proposal["id"]
    assert invalid_range.status_code == 400
