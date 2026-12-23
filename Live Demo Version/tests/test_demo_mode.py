from datetime import date
from io import BytesIO
from types import SimpleNamespace

import httpx
import pytest

from app import create_app
from groq import APIConnectionError
from app.services.groq_service import GroqServiceError, PlanTaskChoice, PlannerAIResponse
from app.services import groq_service


def task_payload(title):
    return {
        "title": title, "description": "", "notes": "", "status": "not_started",
        "priority": "medium", "task_type": "other", "energy_level": "medium",
        "dependencies": [], "start_date": "", "due_date": "",
        "estimated_duration_minutes": 60, "actual_duration_minutes": None,
    }


def set_mode(client, mode):
    return client.put("/api/demo-mode", json={"mode": mode})


def test_mode_switching_is_shared_temporary_and_preserves_records():
    app = create_app({"TESTING": True})
    client = app.test_client()
    other_tab = app.test_client()
    assert client.get("/api/demo-mode").get_json()["data"]["mode"] == "ai_enabled"
    task = client.post("/api/tasks", json=task_payload("Keep this work")).get_json()["data"]["task"]
    for mode in ("human_control", "manual_fallback", "ai_enabled"):
        assert set_mode(client, mode).get_json()["data"]["mode"] == mode
        assert other_tab.get("/api/demo-mode").get_json()["data"]["mode"] == mode
        assert any(item["id"] == task["id"] for item in client.get("/api/tasks").get_json()["data"]["tasks"])
    for value in ("invalid", None, [], {}, 1):
        assert set_mode(client, value).status_code == 400
    assert client.get("/api/demo-mode").get_json()["data"]["mode"] == "ai_enabled"
    assert set_mode(other_tab, "manual_fallback").status_code == 200
    assert create_app({"TESTING": True}).test_client().get("/api/demo-mode").get_json()["data"]["mode"] == "ai_enabled"
    assert client.put("/api/demo-mode", json={"mode": "ai_enabled"}, headers={"Origin": "https://example.com"}).status_code == 403


@pytest.mark.parametrize("path", [
    "/api/chat", "/api/assistant/estimate-duration", "/api/assistant/generate-plan",
    "/api/planner/proposals", "/api/documents/example/analyze",
    "/api/reports/draft", "/api/productivity/insights", "/api/assistant/insights",
])
def test_fallback_blocks_every_ai_endpoint_before_service_and_rate_limit(path, monkeypatch):
    app = create_app({"TESTING": True, "AI_RATE_LIMIT_PER_MINUTE": 1})
    client = app.test_client()
    assert set_mode(client, "manual_fallback").status_code == 200

    def forbidden(*args, **kwargs):
        pytest.fail("AI service was called in manual fallback")

    monkeypatch.setattr(groq_service, "_request_json", forbidden)
    for _ in range(2):
        response = client.post(path, json={})
        assert response.status_code == 503
        assert response.get_json()["error"]["code"] == "ai_simulated_unavailable"
        assert "simulated" in response.get_json()["error"]["message"]
    assert app.extensions["application_state"].ai_request_timestamps == {}


def test_service_guard_blocks_direct_groq_request_in_fallback(monkeypatch):
    app = create_app({"TESTING": True, "GROQ_API_KEY": "test-key"})
    assert set_mode(app.test_client(), "manual_fallback").status_code == 200
    monkeypatch.setattr(groq_service, "Groq", lambda **kwargs: pytest.fail("Groq client created"))
    with app.app_context(), pytest.raises(GroqServiceError) as error:
        groq_service._request_json([])
    assert error.value.code == "ai_simulated_unavailable"


def test_fallback_blocks_draft_with_attachment(monkeypatch):
    app = create_app({"TESTING": True})
    client = app.test_client()
    set_mode(client, "manual_fallback")
    monkeypatch.setattr(
        "app.routes.reports.draft_professional_content",
        lambda *args: pytest.fail("AI should not be called in fallback"),
    )
    response = client.post("/api/reports/draft", data={
        "instructions": "Summarize",
        "files": (BytesIO(b"Private text"), "notes.txt"),
    })
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "ai_simulated_unavailable"
    assert app.extensions["application_state"].documents == {}


def test_manual_task_calendar_and_report_workflows_in_fallback():
    client = create_app({"TESTING": True}).test_client()
    set_mode(client, "manual_fallback")
    task = client.post("/api/tasks", json=task_payload("Manual task")).get_json()["data"]["task"]
    updated = client.put(f"/api/tasks/{task['id']}", json=task_payload("Edited manually"))
    assert updated.status_code == 200
    assert updated.get_json()["data"]["task"]["title"] == "Edited manually"
    today = date.today().isoformat()
    event = client.post("/api/calendar/events", json={
        "title": "Manual planning", "date": today, "end_date": today,
        "start_time": "13:00", "end_time": "14:00",
        "location": "Online", "event_type": "appointment",
    })
    assert event.status_code == 201
    assert client.post("/api/reports/generate", json={"report_type": "work_summary"}).status_code == 200


def test_human_control_review_edit_reject_and_approve(monkeypatch):
    client = create_app({"TESTING": True}).test_client()
    set_mode(client, "human_control")
    assert client.put("/api/profile", json={
        "working_days": [date.today().strftime("%A").lower()],
        "work_start": "09:00", "work_end": "17:00",
    }).status_code == 200
    task = client.post("/api/tasks", json=task_payload("Review work")).get_json()["data"]["task"]
    monkeypatch.setattr(
        "app.services.planning_service.propose_task_order",
        lambda context: PlannerAIResponse(summary="Review", tasks=[
            PlanTaskChoice(task_id=task["id"], duration_minutes=60),
        ]),
    )
    def propose():
        response = client.post("/api/planner/proposals", json={"date": date.today().isoformat()})
        assert response.status_code == 201
        return response.get_json()["data"]["proposal"]

    rejected = propose()
    assert client.get("/api/planner").get_json()["data"]["entries"] == []
    assert client.delete(f"/api/planner/proposals/{rejected['id']}").status_code == 200
    assert client.get("/api/planner").get_json()["data"]["entries"] == []
    proposal = propose()
    block = proposal["blocks"][0]
    edit = client.put(f"/api/planner/proposals/{proposal['id']}/blocks/{block['id']}", json={
        "start_time": block["start_time"], "duration_minutes": 45,
    })
    assert edit.status_code == 200
    assert client.get("/api/planner").get_json()["data"]["entries"] == []
    set_mode(client, "manual_fallback")
    approved = client.post(f"/api/planner/proposals/{proposal['id']}/approve")
    assert approved.status_code == 200
    assert approved.get_json()["data"]["entries"][0]["duration_minutes"] == 45


@pytest.mark.parametrize("mode", ["ai_enabled", "human_control"])
def test_real_ai_failure_remains_distinct_and_manual_work_survives(mode, monkeypatch, caplog):
    client = create_app({"TESTING": True, "GROQ_API_KEY": "test-key"}).test_client()
    set_mode(client, mode)
    def fail(**kwargs):
        raise APIConnectionError(request=httpx.Request("POST", "https://api.groq.com/"))
    monkeypatch.setattr(groq_service, "Groq", lambda **kwargs: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=fail)),
    ))
    response = client.post("/api/chat", json={"message": "Help me plan"})
    assert response.status_code == 502
    assert response.get_json()["error"]["code"] == "groq_connection_error"
    assert "simulated" not in response.get_json()["error"]["message"]
    assert "test-key" not in response.get_data(as_text=True)
    assert "test-key" not in caplog.text
    assert client.post("/api/tasks", json=task_payload("Still possible")).status_code == 201
