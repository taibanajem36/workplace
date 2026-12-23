from datetime import date

import pytest

from app import create_app
from app.routes import assistant as assistant_routes
from app.services.groq_service import (
    AssistantAIResponse,
    DurationEstimateAIResponse,
    GroqServiceError,
    TaskSuggestion,
)
from app.state import get_state


def task_payload(**overrides):
    task = {
        "title": "Prepare service update",
        "description": "Summarize current delivery progress.",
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


def test_chat_uses_relevant_records_and_returns_validated_suggestions(monkeypatch):
    app = create_app({"TESTING": True, "GROQ_API_KEY": "test-key"})
    client = app.test_client()
    task = client.post("/api/tasks", json=task_payload()).get_json()["data"]["task"]
    captured = {}

    def fake_assistant(message, history, context):
        captured.update(message=message, history=history, context=context)
        return AssistantAIResponse(
            message="Start with the high-priority service update.",
            assumptions=[],
            task_suggestions=[
                TaskSuggestion(
                    title="Draft a service update outline",
                    description="List the confirmed delivery milestones.",
                    priority="medium",
                    estimated_duration_minutes=30,
                    due_date=None,
                )
            ],
        )

    monkeypatch.setattr(assistant_routes, "ask_assistant", fake_assistant)
    response = client.post(
        "/api/chat",
        json={
            "message": "Which task should I prioritize?",
            "history": [{"role": "user", "content": "I have limited time."}],
        },
    )

    data = response.get_json()["data"]
    assert response.status_code == 200
    assert captured["context"]["tasks"][0]["id"] == task["id"]
    assert "meetings" not in captured["context"]
    assert len(captured["history"]) == 1
    assert data["assistant"]["task_suggestions"][0]["due_date"] is None
    assert data["suggestions_require_confirmation"] is True
    with app.app_context():
        assert get_state().tasks[task["id"]]["title"] == "Prepare service update"


def test_chat_rejects_invalid_input_without_calling_groq():
    client = create_app({"TESTING": True}).test_client()

    response = client.post("/api/chat", json={"message": " "})
    oversized = client.post("/api/chat", json={"message": "x" * 4001})

    assert response.status_code == 400
    assert oversized.status_code == 400
    assert response.get_json()["error"]["code"] == "validation_error"


def test_chat_reports_missing_key_without_disclosing_configuration():
    client = create_app(
        {
            "TESTING": True,
            "GROQ_API_KEY": "",
            "GROQ_MODEL": "openai/gpt-oss-20b",
        }
    ).test_client()

    response = client.post("/api/chat", json={"message": "Help me plan my work."})

    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "missing_api_key"
    assert "your_groq_api_key" not in response.get_data(as_text=True)
    assert "GROQ_API_KEY" in response.get_json()["error"]["message"]


def test_chat_rate_limit_is_applied_before_groq_call(monkeypatch):
    app = create_app(
        {
            "TESTING": True,
            "AI_RATE_LIMIT_PER_MINUTE": 1,
        }
    )
    client = app.test_client()
    calls = []

    def fake_assistant(message, history, context):
        calls.append(message)
        return AssistantAIResponse(message="A practical suggestion.", assumptions=[])

    monkeypatch.setattr(assistant_routes, "ask_assistant", fake_assistant)
    first = client.post("/api/chat", json={"message": "Help me plan today."})
    second = client.post("/api/chat", json={"message": "Help me plan this week."})

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.get_json()["error"]["code"] == "ai_rate_limited"
    assert len(calls) == 1


def test_invalid_groq_structured_output_is_rejected(monkeypatch):
    from app.services import groq_service

    monkeypatch.setattr(groq_service, "_request_json", lambda messages: {"unexpected": True})
    app = create_app({"TESTING": True, "GROQ_API_KEY": "test-key"})
    with app.app_context(), pytest.raises(GroqServiceError) as error:
        groq_service.ask_assistant(
            "Help me prioritise.",
            [],
            {"language": "en"},
        )

    assert error.value.code == "invalid_ai_response"
    assert "unexpected" not in error.value.message


def test_history_is_not_added_to_shared_application_state(monkeypatch):
    app = create_app({"TESTING": True})
    client = app.test_client()
    monkeypatch.setattr(
        assistant_routes,
        "ask_assistant",
        lambda message, history, context: AssistantAIResponse(
            message="Consider your recorded deadlines.",
            assumptions=[],
        ),
    )
    client.post(
        "/api/chat",
        json={
            "message": "What is due?",
            "history": [{"role": "user", "content": f"Today is {date.today()}."}],
        },
    )

    with app.app_context():
        state = get_state()
        assert not hasattr(state, "chat_history")
        assert not hasattr(state, "conversations")


def test_duration_estimate_endpoint_validates_input_and_returns_suggestion(monkeypatch):
    app = create_app({"TESTING": True})
    client = app.test_client()
    monkeypatch.setattr(
        assistant_routes,
        "estimate_task_duration",
        lambda title, description, task_type: DurationEstimateAIResponse(
            duration_minutes=45,
            rationale="The task includes review and drafting.",
            assumptions=["Source information is ready."],
        ),
    )

    invalid = client.post(
        "/api/assistant/estimate-duration",
        json={"title": "   ", "task_type": "unknown"},
    )
    estimate = client.post(
        "/api/assistant/estimate-duration",
        json={"title": "Prepare a service update", "task_type": "operational"},
    )

    assert invalid.status_code == 400
    assert estimate.status_code == 200
    assert estimate.get_json()["data"]["estimate"]["duration_minutes"] == 45
    assert estimate.get_json()["data"]["estimate"]["assumptions"] == [
        "Source information is ready."
    ]


def test_duration_estimate_uses_only_relevant_completed_work(monkeypatch):
    from app.services import groq_service

    app = create_app({"TESTING": True, "GROQ_API_KEY": "test-key"})
    client = app.test_client()
    client.post(
        "/api/tasks",
        json=task_payload(
            title="Completed service update",
            status="completed",
            actual_duration_minutes=50,
        ),
    )
    client.post(
        "/api/tasks",
        json=task_payload(
            title="Unrelated completed administration",
            status="completed",
            task_type="administration",
            actual_duration_minutes=30,
        ),
    )
    captured = {}

    def fake_completion(messages):
        import json

        captured["context"] = json.loads(messages[1]["content"])
        return {
            "duration_minutes": 55,
            "rationale": "A short draft and review are likely needed.",
            "assumptions": ["The source details are available."],
        }

    monkeypatch.setattr(groq_service, "_request_json", fake_completion)
    with app.app_context():
        result = groq_service.estimate_task_duration(
            "Draft the monthly service update",
            "Summarize confirmed milestones.",
            "operational",
        )

    assert result.duration_minutes == 55
    examples = captured["context"]["similar_completed_work_from_this_session"]
    assert [example["title"] for example in examples] == ["Completed service update"]


def test_assistant_rejects_task_suggestion_with_invented_deadline(monkeypatch):
    from app.services import groq_service

    app = create_app({"TESTING": True, "GROQ_API_KEY": "test-key"})
    monkeypatch.setattr(
        groq_service,
        "_request_json",
        lambda messages: {
            "message": "Here is a proposed task.",
            "assumptions": [],
            "task_suggestions": [
                {
                    "title": "Draft the report",
                    "description": "",
                    "priority": "medium",
                    "estimated_duration_minutes": 60,
                    "due_date": "2030-01-01",
                }
            ],
        },
    )
    with app.app_context(), pytest.raises(GroqServiceError) as error:
        groq_service.ask_assistant(
            "Break down the report.",
            [],
            {"language": "en", "tasks": []},
        )

    assert error.value.code == "invalid_ai_response"
    assert "deadline" in error.value.message
