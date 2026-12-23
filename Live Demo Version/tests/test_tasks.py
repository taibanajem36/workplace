from datetime import date, timedelta

from app import create_app


def task_payload(**overrides):
    task = {
        "title": "Prepare service update",
        "description": "Summarize current delivery progress.",
        "notes": "",
        "status": "not_started",
        "priority": "high",
        "task_type": "operational",
        "energy_level": "medium",
        "start_date": "",
        "due_date": "",
        "estimated_duration_minutes": "90",
        "actual_duration_minutes": "",
    }
    task.update(overrides)
    return task


def test_task_crud_records_completion_and_reopen_timestamps():
    client = create_app({"TESTING": True}).test_client()

    created = client.post("/api/tasks", json=task_payload())
    assert created.status_code == 201
    task = created.get_json()["data"]["task"]
    assert task["id"]
    assert task["estimated_duration_minutes"] == 90
    assert task["actual_duration_minutes"] is None
    assert task["completed_at"] is None

    completed_payload = task_payload(
        status="completed",
        actual_duration_minutes="105",
    )
    completed = client.put(f"/api/tasks/{task['id']}", json=completed_payload)
    completed_task = completed.get_json()["data"]["task"]
    assert completed.status_code == 200
    assert completed_task["created_at"] == task["created_at"]
    assert completed_task["completed_at"]
    assert completed_task["actual_duration_minutes"] == 105

    reopened = client.put(
        f"/api/tasks/{task['id']}",
        json=task_payload(status="in_progress"),
    )
    assert reopened.get_json()["data"]["task"]["completed_at"] is None

    deleted = client.delete(f"/api/tasks/{task['id']}")
    assert deleted.status_code == 200
    assert client.get("/api/tasks").get_json()["data"]["tasks"] == []


def test_task_filters_search_priorities_and_statuses():
    client = create_app({"TESTING": True}).test_client()
    client.post("/api/tasks", json=task_payload(title="Write weekly report"))
    client.post(
        "/api/tasks",
        json=task_payload(
            title="Prepare one-to-one notes",
            priority="low",
            status="in_progress",
        ),
    )

    response = client.get("/api/tasks?search=weekly&priority=high&status=not_started")

    tasks = response.get_json()["data"]["tasks"]
    assert response.status_code == 200
    assert len(tasks) == 1
    assert tasks[0]["title"] == "Write weekly report"

    invalid_filter = client.get("/api/tasks?priority=urgent")
    assert invalid_filter.status_code == 400


def test_task_completion_percentage_can_be_saved_and_updated():
    client = create_app({"TESTING": True}).test_client()
    created = client.post("/api/tasks", json=task_payload(status="in_progress", completion_percent=40))
    assert created.status_code == 201
    task = created.get_json()["data"]["task"]
    assert task["completion_percent"] == 40
    updated = client.put(
        f"/api/tasks/{task['id']}",
        json=task_payload(status="in_progress", completion_percent=75),
    )
    assert updated.get_json()["data"]["task"]["completion_percent"] == 75
    tasks = client.get("/api/tasks?status=in_progress").get_json()["data"]["tasks"]
    assert tasks[0]["completion_percent"] == 75
    cleared = client.put(
        f"/api/tasks/{task['id']}",
        json=task_payload(status="in_progress", completion_percent=""),
    )
    assert cleared.get_json()["data"]["task"]["completion_percent"] is None
    for invalid in (101, -1, 40.5, True):
        assert client.post("/api/tasks", json=task_payload(completion_percent=invalid)).status_code == 400


def test_task_input_validation_and_missing_task_responses():
    client = create_app({"TESTING": True}).test_client()

    invalid_task = task_payload(
        title="   ",
        priority="urgent",
        start_date="2026-05-10",
        due_date="2026-05-01",
        estimated_duration_minutes="0",
    )
    response = client.post("/api/tasks", json=invalid_task)

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "validation_error"
    assert client.put("/api/tasks/missing", json=task_payload()).status_code == 404
    assert client.delete("/api/tasks/missing").status_code == 404


def test_blank_optional_task_dates_and_durations_are_normalized():
    client = create_app({"TESTING": True}).test_client()

    response = client.post(
        "/api/tasks",
        json=task_payload(
            start_date="",
            due_date="",
            estimated_duration_minutes="",
            actual_duration_minutes="",
        ),
    )
    task = response.get_json()["data"]["task"]

    assert task["start_date"] is None
    assert task["due_date"] is None
    assert task["estimated_duration_minutes"] is None
    assert task["actual_duration_minutes"] is None
