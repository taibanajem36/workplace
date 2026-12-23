from datetime import date, timedelta
from io import BytesIO

from app import create_app
from app.services.groq_service import PlanTaskChoice, PlannerAIResponse
from app.state import get_state

WORKING_DAYS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


def configured_client():
    app = create_app({"TESTING": True})
    client = app.test_client()
    response = client.put(
        "/api/profile",
        json={
            "country": "Exampleland",
            "region": "North",
            "annual_leave_entitlement_days": 25,
            "working_days": WORKING_DAYS,
            "work_start": "09:00",
            "work_end": "17:00",
        },
    )
    assert response.status_code == 200
    return app, client


def task_payload(title, **overrides):
    task = {
        "title": title,
        "description": "",
        "notes": "",
        "status": "not_started",
        "priority": "medium",
        "task_type": "operational",
        "energy_level": "medium",
        "dependencies": [],
        "start_date": "",
        "due_date": "",
        "estimated_duration_minutes": None,
        "actual_duration_minutes": None,
    }
    task.update(overrides)
    return task


def holiday_payload(holiday_date, **overrides):
    record = {
        "name": "Founders Day",
        "date": holiday_date.isoformat(),
        "country": "Exampleland",
        "region": "North",
        "source": "Exampleland Government Gazette",
    }
    record.update(overrides)
    return record


def test_calendar_aggregates_real_module_records_and_event_crud():
    app, client = configured_client()
    tomorrow = date.today() + timedelta(days=1)
    task = client.post(
        "/api/tasks",
        json=task_payload("Submit the service update", due_date=tomorrow.isoformat()),
    ).get_json()["data"]["task"]
    event_response = client.post(
        "/api/calendar/events",
        json={
            "title": "Project appointment",
            "date": tomorrow.isoformat(),
            "end_date": tomorrow.isoformat(),
            "start_time": "13:00",
            "end_time": "14:00",
            "location": "Online",
            "event_type": "appointment",
        },
    )
    assert event_response.status_code == 201
    event_id = event_response.get_json()["data"]["event"]["id"]
    with app.app_context():
        state = get_state()
        state.planner_entries["entry-1"] = {
            "title": "Focus block",
            "date": tomorrow.isoformat(),
            "start_time": "09:00",
            "end_time": "10:00",
            "status": "scheduled",
        }
        state.meetings["meeting-1"] = {
            "title": "Team check-in",
            "date": tomorrow.isoformat(),
            "start_time": "10:30",
            "end_time": "11:00",
            "status": "scheduled",
        }

    response = client.get(
        f"/api/calendar?start_date={tomorrow.isoformat()}&end_date={tomorrow.isoformat()}"
    )

    assert response.status_code == 200
    events = response.get_json()["data"]["events"]
    assert {event["source"] for event in events} == {
        "task",
        "calendar",
        "planner",
        "meeting",
    }
    assert next(event for event in events if event["source"] == "task")["task_id"] == task["id"]
    assert next(event for event in events if event["source"] == "calendar")["record_id"] == event_id
    assert client.put(
        f"/api/calendar/events/{event_id}",
        json={
            "title": "Updated appointment",
            "date": tomorrow.isoformat(),
            "event_type": "appointment",
        },
    ).status_code == 200
    assert client.delete(f"/api/calendar/events/{event_id}").status_code == 200
    assert client.delete(f"/api/calendar/events/{event_id}").status_code == 404


def test_leave_conflicts_balance_and_planner_blocking():
    app, client = configured_client()
    start = date.today() + timedelta(days=10)
    end = start + timedelta(days=1)
    client.post(
        "/api/tasks",
        json=task_payload(
            "Critical delivery",
            priority="critical",
            due_date=start.isoformat(),
        ),
    )
    holiday = client.post(
        "/api/calendar/holidays",
        json=holiday_payload(end),
    )
    assert holiday.status_code == 201
    client.post(
        "/api/calendar/events",
        json={
            "title": "Existing appointment",
            "date": start.isoformat(),
            "start_time": "11:00",
            "end_time": "12:00",
        },
    )
    with app.app_context():
        get_state().meetings["meeting-1"] = {
            "title": "Planning meeting",
            "date": end.isoformat(),
            "start_time": "13:00",
            "end_time": "13:30",
            "status": "scheduled",
        }

    leave_response = client.post(
        "/api/calendar/leave",
        json={
            "leave_type": "annual_leave",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "description": "Planned annual leave",
            "status": "planned",
        },
    )

    assert leave_response.status_code == 201
    leave_data = leave_response.get_json()["data"]
    assert {item["type"] for item in leave_data["conflicts"]} == {
        "critical_deadline",
        "meeting",
        "calendar_event",
    }
    leave_id = leave_data["leave"]["id"]
    overview = client.get(
        f"/api/calendar?start_date={start.isoformat()}&end_date={end.isoformat()}"
    ).get_json()["data"]
    assert overview["leave_records"][0]["days_counted"] == 1
    assert overview["leave_balance"] == {
        "year": start.year,
        "entitlement_days": 25,
        "reserved_days": 1,
        "remaining_days": 24,
        "status": "configured",
    }

    planner_response = client.post(
        "/api/assistant/generate-plan",
        json={"date": start.isoformat()},
    )
    assert planner_response.status_code == 400
    assert planner_response.get_json()["error"]["code"] == "recorded_leave"
    assert client.put(
        f"/api/calendar/leave/{leave_id}",
        json={
            "leave_type": "other_day_off",
            "start_date": start.isoformat(),
            "end_date": start.isoformat(),
            "description": "Updated time away",
            "status": "approved",
        },
    ).status_code == 200
    assert client.delete(f"/api/calendar/leave/{leave_id}").status_code == 200


def test_holiday_csv_import_is_validated_atomic_and_provenance_preserving():
    _, client = configured_client()
    valid_csv = (
        "date,name,country,region,source\n"
        "2026-12-25,Year End,Exampleland,North,Official notice supplied by employee\n"
        "2026-12-31,Year Close,Exampleland,,Government calendar URL\n"
    )
    response = client.post(
        "/api/calendar/holidays/import",
        data={"file": (BytesIO(valid_csv.encode()), "holidays.csv")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 201
    imported = response.get_json()["data"]["holidays"]
    assert response.get_json()["data"]["count"] == 2
    assert {holiday["year"] for holiday in imported} == {2026}
    assert all(holiday["source_type"] == "user_provided" for holiday in imported)
    assert all(
        holiday["verification"] == "User-provided; not independently verified."
        for holiday in imported
    )

    invalid_csv = (
        "date,name,country,region,source\n"
        "2027-01-01,Valid,Exampleland,North,Source\n"
        "not-a-date,Invalid,Exampleland,North,Source\n"
    )
    invalid = client.post(
        "/api/calendar/holidays/import",
        data={"file": (BytesIO(invalid_csv.encode()), "invalid.csv")},
        content_type="multipart/form-data",
    )
    assert invalid.status_code == 400
    assert len(client.get("/api/calendar/holidays").get_json()["data"]["holidays"]) == 2

    filtered = client.get("/api/calendar/holidays?year=2026&country=Exampleland&region=North")
    assert [holiday["name"] for holiday in filtered.get_json()["data"]["holidays"]] == [
        "Year End",
        "Year Close",
    ]


def test_public_holidays_are_region_aware_and_calendar_recommends_only_free_bridge_days(
    monkeypatch,
):
    app, client = configured_client()
    target = date.today() + timedelta(days=10)
    candidate_before = target - timedelta(days=1)
    candidate_after = target + timedelta(days=1)
    task = client.post(
        "/api/tasks",
        json=task_payload("Follow up after the holiday"),
    ).get_json()["data"]["task"]
    client.post("/api/calendar/holidays", json=holiday_payload(target))
    with app.app_context():
        state = get_state()
        state.meetings["meeting-1"] = {
            "title": "Busy before holiday",
            "date": candidate_before.isoformat(),
            "status": "scheduled",
        }
    overview = client.get(
        f"/api/calendar?start_date={target.isoformat()}&end_date={target.isoformat()}"
    ).get_json()["data"]
    suggestions = overview["bridge_suggestions"]
    assert [item["date"] for item in suggestions] == [candidate_after.isoformat()]

    client.post(
        "/api/calendar/holidays",
        json=holiday_payload(target, name="Southern Region Day", region="South"),
    )
    filtered = client.get(
        f"/api/calendar?start_date={target.isoformat()}&end_date={target.isoformat()}"
    ).get_json()["data"]["events"]
    assert [event["title"] for event in filtered if event["source"] == "public_holiday"] == [
        "Founders Day"
    ]

    monkeypatch.setattr(
        "app.services.planning_service.propose_task_order",
        lambda context: PlannerAIResponse(
            summary="Schedule the eligible task.",
            tasks=[PlanTaskChoice(task_id=task["id"], duration_minutes=60)],
        ),
    )
    client.put(
        "/api/profile",
        json={
            "country": "Otherland",
            "working_days": WORKING_DAYS,
            "work_start": "09:00",
            "work_end": "17:00",
        },
    )
    response = client.post(
        "/api/assistant/generate-plan",
        json={"date": target.isoformat()},
    )
    assert response.status_code == 201


def test_holiday_crud_validation_and_duplicate_rejection():
    _, client = configured_client()
    holiday_date = date.today() + timedelta(days=20)
    payload = holiday_payload(holiday_date)
    created = client.post("/api/calendar/holidays", json=payload)
    assert created.status_code == 201
    holiday_id = created.get_json()["data"]["holiday"]["id"]
    assert client.post("/api/calendar/holidays", json=payload).status_code == 409
    assert client.put(
        f"/api/calendar/holidays/{holiday_id}",
        json={**payload, "name": "Corrected Holiday"},
    ).status_code == 200
    assert client.delete(f"/api/calendar/holidays/{holiday_id}").status_code == 200
    invalid = client.post(
        "/api/calendar/holidays",
        json={**payload, "date": "not-a-date", "source": ""},
    )
    assert invalid.status_code == 400
    assert client.get("/api/calendar?start_date=2026-01-01&end_date=2026-04-01").status_code == 400
