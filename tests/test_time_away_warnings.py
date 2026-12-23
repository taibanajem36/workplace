from io import BytesIO

import pytest

from app import create_app


@pytest.fixture
def client():
    client = create_app({"TESTING": True}).test_client()
    assert client.put("/api/profile", json={"country": "Exampleland", "region": "North"}).status_code == 200
    for payload in [
        {
            "leave_type": "annual_leave",
            "start_date": "2027-01-03",
            "end_date": "2027-01-04",
            "description": "Annual leave",
            "status": "approved",
        },
    ]:
        assert client.post("/api/calendar/leave", json=payload).status_code == 201
    for payload in [
        {"name": "Holiday", "date": "2027-01-06", "end_date": "2027-01-07",
         "country": "Exampleland", "region": "North", "source": "Calendar"},
        {"name": "Different region", "date": "2027-01-08", "country": "Exampleland",
         "region": "South", "source": "Calendar"},
        {"name": "Different country", "date": "2027-01-09", "country": "Elsewhere",
         "source": "Calendar"},
    ]:
        assert client.post("/api/calendar/holidays", json=payload).status_code == 201
    return client


def warnings(response):
    assert response.status_code in (200, 201)
    return response.get_json()["data"].get("time_away_warnings", [])


def test_task_range_partial_dates_and_no_conflicts(client):
    payload = {"title": "Long task", "start_date": "2027-01-01", "due_date": "2027-01-10"}
    response = client.post("/api/tasks", json=payload)
    found = warnings(response)
    assert [(item["type"], item["start_date"], item["end_date"]) for item in found] == [
        ("leave", "2027-01-03", "2027-01-04"),
        ("holiday", "2027-01-06", "2027-01-07"),
    ]
    task_id = response.get_json()["data"]["task"]["id"]
    assert client.get("/api/tasks").get_json()["data"]["tasks"][0]["id"] == task_id
    assert warnings(client.put(f"/api/tasks/{task_id}", json={
        "title": "Changed task", "due_date": "2027-01-07",
    }))[0]["type"] == "holiday"
    assert warnings(client.post("/api/tasks", json={
        "title": "Start only", "start_date": "2027-01-03",
    }))[0]["type"] == "leave"
    for day in ("2027-01-02", "2027-01-08", "2027-01-09"):
        assert warnings(client.post("/api/tasks", json={"title": "No conflict", "due_date": day})) == []
    assert warnings(client.post("/api/tasks", json={"title": "No date"})) == []


@pytest.mark.parametrize(
    ("path", "key", "payload"),
    [
        ("/api/calendar/events", "event", {
            "title": "Event", "date": "2027-01-02", "end_date": "2027-01-03",
        }),
        ("/api/meetings", "meeting", {
            "title": "Meeting", "date": "2027-01-03",
            "start_time": "10:00", "end_time": "11:00",
        }),
        ("/api/operational-plan", "activity", {
            "title": "Activity", "plan_year": 2027, "target_date": "2027-01-03",
        }),
        ("/api/productivity/goals", "goal", {
            "title": "Goal", "target_date": "2027-01-03", "priority": "high",
            "category": "project", "status": "not_started",
        }),
    ],
)
def test_other_items_warn_on_create_and_update(client, path, key, payload):
    response = client.post(path, json=payload)
    assert warnings(response)[0]["type"] == "leave"
    item_id = response.get_json()["data"][key]["id"]
    changed = dict(payload)
    if key == "event":
        changed.update(date="2027-01-06", end_date="2027-01-07")
    elif key == "meeting":
        changed["date"] = "2027-01-06"
    else:
        changed["target_date"] = "2027-01-06"
    updated = client.put(f"{path}/{item_id}", json=changed)
    assert warnings(updated)[0]["type"] == "holiday"
    assert updated.get_json()["data"][key]["id"] == item_id


def test_imported_activities_are_checked(client):
    csv = b"plan_year,title,target_date\n2027,Imported activity,2027-01-04\n2027,Other activity,2027-01-02\n"
    response = client.post(
        "/api/operational-plan/import",
        data={"file": (BytesIO(csv), "plan.csv")},
        content_type="multipart/form-data",
    )
    assert response.get_json()["data"]["count"] == 2
    found = warnings(response)
    assert len(found) == 1
    assert found[0]["item_title"] == "Imported activity"
    assert found[0]["type"] == "leave"


def test_planner_reports_time_away_even_on_nonworking_days(client):
    assert client.put("/api/profile", json={
        "country": "Exampleland", "region": "North",
        "working_days": ["monday"], "work_start": "09:00", "work_end": "17:00",
    }).status_code == 200
    for day, expected in [
        ("2027-01-03", "recorded_leave"),
        ("2027-01-06", "public_holiday"),
        ("2027-01-10", "non_working_day"),
    ]:
        response = client.post("/api/assistant/generate-plan", json={"date": day})
        assert response.status_code == 400
        assert response.get_json()["error"]["code"] == expected
