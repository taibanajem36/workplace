from app import create_app
from app.state import ApplicationState, get_state


def test_health_endpoint_returns_standard_json_response():
    client = create_app({"TESTING": True}).test_client()

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.get_json() == {
        "success": True,
        "data": {"status": "ok", "application": "My Work Assistant AI"},
        "error": None,
    }


def test_health_response_includes_security_and_no_store_headers():
    response = create_app({"TESTING": True}).test_client().get("/api/health")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cache-Control"] == "no-store"


def test_state_changes_reject_cross_origin_and_fetch_metadata_requests():
    client = create_app({"TESTING": True}).test_client()

    cross_origin = client.post(
        "/api/chat",
        json={"message": "Help me plan my work."},
        headers={"Origin": "https://attacker.example"},
    )
    cross_site = client.post(
        "/api/chat",
        json={"message": "Help me plan my work."},
        headers={"Sec-Fetch-Site": "cross-site"},
    )

    assert cross_origin.status_code == 403
    assert cross_site.status_code == 403
    assert cross_origin.get_json()["error"]["code"] == "cross_origin_write_rejected"


def test_same_origin_and_non_browser_api_writes_reach_route_validation():
    client = create_app({"TESTING": True}).test_client()

    same_origin = client.post(
        "/api/chat",
        json={},
        headers={"Origin": "http://localhost"},
    )
    non_browser = client.post("/api/chat", json={})

    assert same_origin.status_code == 400
    assert same_origin.get_json()["error"]["code"] == "validation_error"
    assert non_browser.status_code == 400
    assert non_browser.get_json()["error"]["code"] == "validation_error"


def test_homepage_serves_accessible_shell_and_local_assets():
    client = create_app({"TESTING": True}).test_client()

    response = client.get("/")

    assert response.status_code == 200
    assert b'<html lang="en" dir="ltr">' in response.data
    assert b"Skip to main content" in response.data
    assert b"Session-only workspace" in response.data
    assert client.get("/static/css/style.css").status_code == 200
    assert client.get("/static/js/app.js").status_code == 200
    assert client.get("/static/js/geography.js").status_code == 200
    unsaved_changes = client.get("/static/js/unsaved_changes.js")
    assert unsaved_changes.status_code == 200
    assert b"You have unsaved changes. Discard them?" in unsaved_changes.data
    assert b"Save these changes?" in unsaved_changes.data


def test_help_contains_searchable_faq():
    response = create_app({"TESTING": True}).test_client().get("/")
    assert b"Frequently asked questions" in response.data
    assert b"Why do I need to save preferences after signing in?" in response.data
    assert b"How do I change my password?" in response.data
    assert b"What should I do when a task conflict appears?" in response.data
    assert b"How do I plan my work for the week?" in response.data
    assert b"How do I link a task to the operational plan?" in response.data
    assert b"Are my account and records saved permanently?" not in response.data
    assert b"Can I recover a forgotten password?" not in response.data
    assert b'id="password-form"' in response.data


def test_settings_page_has_country_dropdown_and_timezone_text_input():
    client = create_app({"TESTING": True}).test_client()

    response = client.get("/")

    assert b'<select id="country-select" name="country"' in response.data
    assert b'id="country-search"' not in response.data
    assert b"Search by country name, then choose a result." not in response.data
    assert b'name="timezone" type="text" maxlength="100"' in response.data
    assert b'<select name="timezone"' not in response.data
    assert b"Obtain any required consent and approval" in response.data


def test_dashboard_filters_follow_alerts_and_precede_task_overview():
    response = create_app({"TESTING": True}).test_client().get("/")
    html = response.data
    assert html.index(b'id="dashboard-alerts-heading"') < html.index(b'id="dashboard-filter-form"')
    assert html.index(b'id="dashboard-filter-form"') < html.index(b'aria-label="Task overview"')
    assert b'id="dashboard-ai-summary-clear" hidden disabled' in html


def test_reports_page_has_reports_but_no_document_library():
    response = create_app({"TESTING": True}).test_client().get("/")

    assert b'id="report-form"' in response.data
    assert b'id="report-draft-form"' in response.data
    assert b'id="document-library-heading"' not in response.data
    assert b'id="document-upload-form"' not in response.data
    assert b'id="document-analysis"' not in response.data


def test_each_app_has_one_shared_but_isolated_in_memory_state():
    first_app = create_app({"TESTING": True})
    second_app = create_app({"TESTING": True})

    first_state = first_app.extensions["application_state"]
    assert isinstance(first_state, ApplicationState)
    assert first_state is first_app.extensions["application_state"]
    assert first_state is not second_app.extensions["application_state"]
    assert first_state.tasks == {}
    with first_app.app_context():
        assert get_state() is first_state


def test_unknown_api_route_returns_safe_json_error():
    response = create_app({"TESTING": True}).test_client().get("/api/not-a-route")

    assert response.status_code == 404
    assert response.get_json() == {
        "success": False,
        "data": None,
        "error": {
            "code": "not_found",
            "message": "The requested resource was not found.",
        },
    }
