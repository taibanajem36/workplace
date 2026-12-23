from datetime import date

from app import create_app
from app.services.groq_service import PlannerAIResponse, PlanTaskChoice


def test_proposal_duration_is_validated_and_only_applied_on_approval(monkeypatch):
    client = create_app({"TESTING": True}).test_client()
    weekday = date.today().strftime("%A").lower()
    assert client.put("/api/profile", json={
        "working_days": [weekday], "work_start": "09:00", "work_end": "17:00",
    }).status_code == 200
    task = client.post("/api/tasks", json={
        "title": "Review", "description": "", "notes": "", "status": "not_started",
        "priority": "medium", "task_type": "other", "energy_level": "medium",
        "dependencies": [], "start_date": "", "due_date": "",
        "estimated_duration_minutes": 60, "actual_duration_minutes": None,
    }).get_json()["data"]["task"]
    monkeypatch.setattr(
        "app.services.planning_service.propose_task_order",
        lambda context: PlannerAIResponse(
            summary="Review", tasks=[PlanTaskChoice(task_id=task["id"], duration_minutes=60)]
        ),
    )
    proposal = client.post("/api/planner/proposals", json={"date": date.today().isoformat()}).get_json()["data"]["proposal"]
    block = proposal["blocks"][0]
    url = f"/api/planner/proposals/{proposal['id']}/blocks/{block['id']}"
    invalid = client.put(url, json={"start_time": block["start_time"], "duration_minutes": 181})
    assert invalid.status_code == 400
    updated = client.put(url, json={"start_time": block["start_time"], "duration_minutes": 45})
    assert updated.status_code == 200
    edited = updated.get_json()["data"]["proposal"]["blocks"][0]
    assert edited["duration_minutes"] == 45
    assert edited["estimated_by_ai"] is False
    assert client.get("/api/planner").get_json()["data"]["entries"] == []
    approved = client.post(f"/api/planner/proposals/{proposal['id']}/approve")
    assert approved.status_code == 200
    assert approved.get_json()["data"]["entries"][0]["duration_minutes"] == 45


def test_approval_rejects_stale_reviewed_proposal(monkeypatch):
    client = create_app({"TESTING": True}).test_client()
    assert client.put("/api/profile", json={
        "working_days": [date.today().strftime("%A").lower()],
        "work_start": "09:00", "work_end": "17:00",
    }).status_code == 200
    task = client.post("/api/tasks", json={"title": "Review"}).get_json()["data"]["task"]
    monkeypatch.setattr(
        "app.services.planning_service.propose_task_order",
        lambda context: PlannerAIResponse(
            summary="Review", tasks=[PlanTaskChoice(task_id=task["id"], duration_minutes=60)]
        ),
    )
    proposal = client.post(
        "/api/planner/proposals", json={"date": date.today().isoformat()}
    ).get_json()["data"]["proposal"]
    block = proposal["blocks"][0]
    snapshot = {
        "expected_target_date": proposal["target_date"],
        "expected_blocks": proposal["blocks"],
    }
    edit = client.put(
        f"/api/planner/proposals/{proposal['id']}/blocks/{block['id']}",
        json={"start_time": block["start_time"], "duration_minutes": 45},
    )
    assert edit.status_code == 200
    approval_url = f"/api/planner/proposals/{proposal['id']}/approve"
    stale = client.post(approval_url, json=snapshot)
    assert stale.status_code == 409
    assert stale.get_json()["error"]["code"] == "proposal_changed"
    assert client.get("/api/planner").get_json()["data"]["entries"] == []
    updated = edit.get_json()["data"]["proposal"]
    response = client.post(approval_url, json={
        "expected_target_date": updated["target_date"],
        "expected_blocks": updated["blocks"],
    })
    assert response.status_code == 200
    assert response.get_json()["data"]["entries"][0]["duration_minutes"] == 45
