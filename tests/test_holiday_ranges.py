from datetime import date, timedelta
from io import BytesIO

from app import create_app
from app.services.assistant_context_service import build_relevant_context


def setup_client():
    app = create_app({"TESTING": True})
    client = app.test_client()
    assert client.put("/api/profile", json={
        "country": "Exampleland",
        "working_days": [
            "monday", "tuesday", "wednesday", "thursday",
            "friday", "saturday", "sunday",
        ],
        "work_start": "09:00",
        "work_end": "17:00",
        "annual_leave_entitlement_days": 25,
    }).status_code == 200
    return app, client


def holiday(start, end=None, **extra):
    return {
        "name": "Spring holiday",
        "date": start.isoformat(),
        "end_date": end.isoformat() if end else None,
        "country": "Exampleland",
        "region": "",
        "source": "Official calendar",
        **extra,
    }


def test_range_affects_calendar_planner_leave_dashboard_and_assistant():
    app, client = setup_client()
    start = date.today() - timedelta(days=1)
    end = start + timedelta(days=2)
    response = client.post("/api/calendar/holidays", json=holiday(start, end))
    assert response.status_code == 201
    record = response.get_json()["data"]["holiday"]
    assert record["end_date"] == end.isoformat()

    for offset in range(3):
        day = start + timedelta(days=offset)
        overview = client.get(
            f"/api/calendar?start_date={day}&end_date={day}"
        ).get_json()["data"]
        event = next(item for item in overview["events"] if item["source"] == "public_holiday")
        assert (event["date"], event["end_date"]) == (start.isoformat(), end.isoformat())
        response = client.post("/api/assistant/generate-plan", json={"date": day.isoformat()})
        assert response.status_code == 400
        assert response.get_json()["error"]["code"] == "public_holiday"

    leave_start = start - timedelta(days=1)
    leave_end = end + timedelta(days=1)
    assert client.post("/api/calendar/leave", json={
        "leave_type": "annual_leave",
        "start_date": leave_start.isoformat(),
        "end_date": leave_end.isoformat(),
        "description": "Time off",
        "status": "planned",
    }).status_code == 201
    overview = client.get(
        f"/api/calendar?start_date={start}&end_date={end}&year={start.year}"
    ).get_json()["data"]
    assert overview["leave_records"][0]["days_counted"] == 2
    assert client.get("/api/dashboard").get_json()["data"]["upcoming_holidays"][0]["id"] == record["id"]
    with app.app_context():
        result = build_relevant_context("public holidays")
    assert result["public_holidays"][0]["end_date"] == end.isoformat()


def test_year_filter_edit_delete_validation_and_duplicate_overlap():
    _, client = setup_client()
    start = date(2026, 12, 30)
    end = date(2027, 1, 2)
    payload = holiday(start, end)
    response = client.post("/api/calendar/holidays", json=payload)
    holiday_id = response.get_json()["data"]["holiday"]["id"]
    for year in (2026, 2027):
        records = client.get(f"/api/calendar/holidays?year={year}").get_json()["data"]["holidays"]
        assert [record["id"] for record in records] == [holiday_id]
    assert client.post("/api/calendar/holidays", json=holiday(end)).status_code == 409
    assert client.post("/api/calendar/holidays", json=holiday(end + timedelta(days=1))).status_code == 201
    assert client.put(f"/api/calendar/holidays/{holiday_id}", json={
        **payload, "end_date": (start - timedelta(days=1)).isoformat()
    }).status_code == 400
    assert client.put(f"/api/calendar/holidays/{holiday_id}", json={
        **payload, "end_date": (start + timedelta(days=366)).isoformat()
    }).status_code == 400
    updated = client.put(f"/api/calendar/holidays/{holiday_id}", json={**payload, "end_date": ""})
    assert updated.status_code == 200
    assert updated.get_json()["data"]["holiday"]["end_date"] is None
    assert client.delete(f"/api/calendar/holidays/{holiday_id}").status_code == 200


def test_bridge_suggestions_are_outside_the_entire_holiday_period():
    _, client = setup_client()
    start = date(date.today().year, 6, 10)
    end = start + timedelta(days=2)
    assert client.post("/api/calendar/holidays", json=holiday(start, end)).status_code == 201
    result = client.get(
        f"/api/calendar?start_date={start}&end_date={end}"
    ).get_json()["data"]
    assert {item["date"] for item in result["bridge_suggestions"]} == {
        (start - timedelta(days=1)).isoformat(),
        (end + timedelta(days=1)).isoformat(),
    }


def test_import_ranges_is_atomic_and_legacy_csv_still_works():
    _, client = setup_client()
    invalid = (
        "date,end_date,name,country,region,source\n"
        "2026-03-01,2026-03-03,Holiday,Exampleland,,Notice\n"
        "2026-03-03,2026-03-05,Holiday,Exampleland,,Notice\n"
    )
    response = client.post("/api/calendar/holidays/import", data={
        "file": (BytesIO(invalid.encode()), "holidays.csv"),
    }, content_type="multipart/form-data")
    assert response.status_code == 409
    assert client.get("/api/calendar/holidays").get_json()["data"]["holidays"] == []
    valid = (
        "date,end_date,name,country,region,source\n"
        "2026-03-01,2026-03-03,Holiday,Exampleland,,Notice\n"
        "2026-03-10,,Another holiday,Exampleland,,Notice\n"
    )
    response = client.post("/api/calendar/holidays/import", data={
        "file": (BytesIO(valid.encode()), "holidays.csv"),
    }, content_type="multipart/form-data")
    assert response.status_code == 201
    records = response.get_json()["data"]["holidays"]
    assert [record["end_date"] for record in records] == ["2026-03-03", None]
