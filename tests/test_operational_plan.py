from datetime import date, timedelta
from io import BytesIO

from app import create_app
from app.services.assistant_context_service import build_relevant_context
from app.services.planning_service import _plan_context


def activity_payload(**overrides):
    activity = {
        "activity_code": "OPS-01",
        "plan_year": date.today().year,
        "strategic_objective": "Improve service delivery",
        "operational_objective": "Provide timely employee support",
        "title": "Quarterly service review",
        "description": "Review service outcomes using confirmed records.",
        "responsible_department": "Operations",
        "responsibility": "Prepare the review package",
        "performance_indicators": ["Average response time"],
        "expected_outputs": ["Quarterly analysis"],
        "deliverables": ["Approved service review"],
        "target_date": (date.today() + timedelta(days=20)).isoformat(),
        "status": "in_progress",
        "completion_percent": 30,
        "progress_mode": "manual",
        "supporting_information": "Refer to the department plan.",
        "source_reference": "Department plan, activity 1",
    }
    activity.update(overrides)
    return activity


def task_update_payload(task, **overrides):
    fields = (
        "title",
        "description",
        "notes",
        "status",
        "priority",
        "task_type",
        "energy_level",
        "dependencies",
        "operational_activity_id",
        "start_date",
        "due_date",
        "estimated_duration_minutes",
        "actual_duration_minutes",
    )
    payload = {field: task[field] for field in fields}
    payload.update(overrides)
    return payload


def test_operational_activity_crud_filters_and_linked_task_progress():
    client = create_app({"TESTING": True}).test_client()

    created = client.post("/api/operational-plan", json=activity_payload())
    assert created.status_code == 201
    activity = created.get_json()["data"]["activity"]
    activity_id = activity["id"]
    assert activity["source_type"] == "user_provided"
    assert activity["verification"] == "User-provided; not independently verified."
    assert activity["progress_percent"] == 30

    duplicate = client.post("/api/operational-plan", json=activity_payload())
    assert duplicate.status_code == 409
    assert client.get("/api/operational-plan?year=not-a-year").status_code == 400
    assert client.get(
        f"/api/operational-plan?year={date.today().year}&search=service"
    ).get_json()["data"]["summary"]["total"] == 1

    first_task = client.post(
        "/api/tasks",
        json={
            "title": "Prepare the service review",
            "operational_activity_id": activity_id,
        },
    ).get_json()["data"]["task"]
    second_task = client.post(
        "/api/tasks",
        json={
            "title": "Validate response-time data",
            "operational_activity_id": activity_id,
        },
    ).get_json()["data"]["task"]
    assert client.put(
        f"/api/tasks/{first_task['id']}",
        json=task_update_payload(first_task, status="completed"),
    ).status_code == 200
    linked_update = client.put(
        f"/api/operational-plan/{activity_id}",
        json=activity_payload(progress_mode="linked_tasks"),
    )
    assert linked_update.status_code == 200
    rolled_up = linked_update.get_json()["data"]["activity"]
    assert rolled_up["progress_percent"] == 50
    assert rolled_up["status"] == "in_progress"
    assert rolled_up["linked_task_count"] == 2
    assert client.get(
        f"/api/operational-plan?status=in_progress&year={date.today().year}"
    ).get_json()["data"]["activities"][0]["id"] == activity_id
    assert client.delete(f"/api/operational-plan/{activity_id}").status_code == 409

    assert client.put(
        f"/api/tasks/{second_task['id']}",
        json=task_update_payload(second_task, status="completed"),
    ).status_code == 200
    completed = client.get(
        f"/api/operational-plan?year={date.today().year}&status=completed"
    ).get_json()["data"]["activities"][0]
    assert completed["progress_percent"] == 100
    assert completed["status"] == "completed"

    assert client.put(
        f"/api/tasks/{first_task['id']}",
        json=task_update_payload(
            first_task,
            status="completed",
            operational_activity_id=None,
        ),
    ).status_code == 200
    assert client.put(
        f"/api/tasks/{second_task['id']}",
        json=task_update_payload(
            second_task,
            status="completed",
            operational_activity_id=None,
        ),
    ).status_code == 200
    assert client.delete(f"/api/operational-plan/{activity_id}").status_code == 200
    assert client.delete(f"/api/operational-plan/{activity_id}").status_code == 404


def test_task_links_are_validated_and_reach_assistant_and_planner_context():
    app = create_app({"TESTING": True})
    client = app.test_client()
    invalid = client.post(
        "/api/tasks",
        json={
            "title": "Unlinked task",
            "operational_activity_id": "missing-activity",
        },
    )
    assert invalid.status_code == 400
    assert invalid.get_json()["error"]["code"] == "invalid_operational_activity"

    activity = client.post(
        "/api/operational-plan",
        json=activity_payload(progress_mode="linked_tasks"),
    ).get_json()["data"]["activity"]
    task = client.post(
        "/api/tasks",
        json={
            "title": "Prepare service evidence",
            "operational_activity_id": activity["id"],
        },
    ).get_json()["data"]["task"]

    with app.app_context():
        assistant_context = build_relevant_context(
            "Which tasks support the operational activity?"
        )
        planner_context = _plan_context(
            date.today(),
            {"work_start": "09:00", "work_end": "17:00"},
            {},
            [task],
            {"available_intervals": [], "available_minutes": 0, "busy_intervals": []},
            {
                "tasks": {task["id"]: task},
                "operational_activities": {activity["id"]: {
                    **activity,
                    "id": activity["id"],
                    "progress_mode": "linked_tasks",
                    "completion_percent": 0,
                }},
            },
        )

    assert assistant_context["tasks"][0]["operational_activity_id"] == activity["id"]
    assert assistant_context["operational_activities"][0]["linked_tasks"][0]["title"] == (
        "Prepare service evidence"
    )
    assert planner_context["eligible_tasks"][0]["operational_activity_title"] == (
        "Quarterly service review"
    )
    assert planner_context["operational_activities"][0]["linked_task_count"] == 1


def test_operational_plan_csv_import_is_validated_atomic_and_provenance_preserving():
    client = create_app({"TESTING": True}).test_client()
    csv_content = (
        "plan_year,title,activity_code,target_date,performance_indicators,"
        "expected_outputs,deliverables,source_reference\n"
        f'{date.today().year},Annual service review,CSV-01,'
        f'{(date.today() + timedelta(days=10)).isoformat()},'
        "Response time|Resolution rate,Quarterly analysis,Reviewed plan,Annual Plan page 8\n"
    )
    valid = client.post(
        "/api/operational-plan/import",
        data={"file": (BytesIO(csv_content.encode()), "plan.csv")},
        content_type="multipart/form-data",
    )
    assert valid.status_code == 201
    imported = valid.get_json()["data"]["activities"][0]
    assert imported["source_type"] == "imported_csv"
    assert imported["performance_indicators"] == [
        "Response time",
        "Resolution rate",
    ]
    assert imported["source_reference"] == "Annual Plan page 8"
    assert imported["verification"] == "User-provided; not independently verified."

    invalid_csv = (
        "plan_year,title,activity_code\n"
        f"{date.today().year},Valid first row,CSV-02\n"
        "1800,Invalid second row,CSV-03\n"
    )
    invalid = client.post(
        "/api/operational-plan/import",
        data={"file": (BytesIO(invalid_csv.encode()), "invalid.csv")},
        content_type="multipart/form-data",
    )
    assert invalid.status_code == 400
    records = client.get("/api/operational-plan").get_json()["data"]["activities"]
    assert [activity["activity_code"] for activity in records] == ["CSV-01"]
