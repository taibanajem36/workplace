from app import create_app


def test_password_change_requires_current_password_and_revokes_other_sessions(anonymous_clients):
    app = create_app({"TESTING": True})
    first, other, stranger = app.test_client(), app.test_client(), app.test_client()
    credentials = {"username": "maya", "password": "original password"}
    assert stranger.put("/api/auth/password", json={}).status_code == 401
    assert first.post("/api/auth/register", json=credentials).status_code == 201
    assert first.put("/api/settings", json={}).status_code == 200
    assert other.post("/api/auth/login", json=credentials).status_code == 200
    assert other.put("/api/settings", json={}).status_code == 200
    assert first.put("/api/auth/password", json={"current_password": "incorrect", "new_password": "replacement password"}).status_code == 400
    assert first.put("/api/auth/password", json={"current_password": "original password", "new_password": "short"}).status_code == 400
    assert first.put("/api/auth/password", json={"current_password": "original password", "new_password": "replacement password"}).status_code == 200
    assert first.get("/api/tasks").status_code == 200
    assert other.get("/api/tasks").status_code == 401
    assert other.get("/api/auth/session").get_json()["data"]["username"] is None
    assert stranger.post("/api/auth/login", json=credentials).status_code == 401
    assert stranger.post("/api/auth/login", json={"username": "maya", "password": "replacement password"}).status_code == 200


def test_accounts_require_preferences_and_have_separate_settings(anonymous_clients):
    app = create_app({"TESTING": True})
    first = app.test_client()
    second = app.test_client()

    assert first.get("/api/settings").status_code == 401
    assert first.post("/api/auth/register", json={"username": "maya", "password": "correct horse battery"}).status_code == 201
    assert first.get("/api/tasks").status_code == 403
    assert first.put("/api/settings", json={"appearance_mode": "dark"}).status_code == 200
    assert first.get("/api/tasks").status_code == 200
    assert second.post("/api/auth/register", json={"username": "sam", "password": "another long password"}).status_code == 201
    assert second.get("/api/settings").get_json()["data"]["settings"]["appearance_mode"] == "light"
    assert first.post("/api/auth/logout").status_code == 200
    assert first.get("/api/tasks").status_code == 401
    assert first.post("/api/auth/login", json={"username": "maya", "password": "incorrect password"}).status_code == 401
    assert first.post("/api/auth/login", json={"username": "maya", "password": "correct horse battery"}).status_code == 200
    assert first.get("/api/tasks").status_code == 403
    assert first.get("/api/settings").get_json()["data"]["settings"]["appearance_mode"] == "dark"
    assert first.put("/api/settings", json={"appearance_mode": "invalid"}).status_code == 400
    assert first.get("/api/tasks").status_code == 403


def test_profile_get_returns_empty_session_defaults_and_put_updates_profile():
    client = create_app({"TESTING": True}).test_client()

    initial_response = client.get("/api/profile")

    assert initial_response.status_code == 200
    assert initial_response.get_json()["data"]["profile"]["full_name"] == ""

    profile = {
        "full_name": "Maya Haddad",
        "job_title": "Research Officer",
        "department": "Operations",
        "work_email": "maya@example.org",
        "country": "Jordan",
        "region": "",
        "timezone": "Asia/Amman",
        "annual_leave_entitlement_days": None,
        "preferred_language": "ar",
        "working_days": ["sunday", "monday", "tuesday"],
        "work_start": "08:30",
        "work_end": "16:00",
    }
    response = client.put("/api/profile", json=profile)

    assert response.status_code == 200
    assert response.get_json()["data"]["profile"] == profile
    assert client.get("/api/profile").get_json()["data"]["profile"] == profile


def test_profile_rejects_invalid_email_hours_timezone_and_unknown_fields():
    client = create_app({"TESTING": True}).test_client()

    invalid_profile = {
        "full_name": "Maya Haddad",
        "work_email": "not-an-email",
        "timezone": "Not/A_Timezone",
        "working_days": ["monday", "monday"],
        "work_start": "17:00",
        "work_end": "09:00",
        "unexpected": "must not be accepted",
    }
    response = client.put("/api/profile", json=invalid_profile)

    assert response.status_code == 400
    assert response.get_json() == {
        "success": False,
        "data": None,
        "error": {
            "code": "validation_error",
            "message": "Please check the information and try again.",
        },
    }
    assert client.get("/api/profile").get_json()["data"]["profile"]["full_name"] == ""


def test_settings_are_validated_and_shared_for_the_running_app():
    client = create_app({"TESTING": True}).test_client()

    defaults = client.get("/api/settings").get_json()["data"]["settings"]
    assert defaults == {
        "appearance_mode": "light",
        "color_theme": "classic",
        "primary_color": "#4a5ed8",
        "accent_color": "#167f78",
        "default_calendar_view": "week",
        "productivity_preferences": "",
    }

    settings = {
        "appearance_mode": "dark",
        "color_theme": "custom",
        "primary_color": "#2a4b8d",
        "accent_color": "#136f63",
        "default_calendar_view": "month",
        "productivity_preferences": "Focus work in the morning",
    }
    response = client.put("/api/settings", json=settings)

    assert response.status_code == 200
    assert response.get_json()["data"]["settings"] == settings
    assert client.get("/api/settings").get_json()["data"]["settings"] == settings


def test_custom_theme_accepts_light_and_dark_picker_colors():
    client = create_app({"TESTING": True}).test_client()

    response = client.put(
        "/api/settings",
        json={
            "appearance_mode": "light",
            "color_theme": "custom",
            "primary_color": "#FFFFFF",
            "accent_color": "#000000",
            "default_calendar_view": "week",
            "productivity_preferences": "",
        },
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["settings"]["primary_color"] == "#ffffff"
    assert response.get_json()["data"]["settings"]["accent_color"] == "#000000"


def test_settings_reject_invalid_values_without_changing_saved_data():
    client = create_app({"TESTING": True}).test_client()
    before = client.get("/api/settings").get_json()["data"]["settings"]

    response = client.put(
        "/api/settings",
        json={
            "appearance_mode": "neon",
            "color_theme": "unknown",
            "primary_color": "#ffffff",
            "accent_color": "red",
            "default_calendar_view": "year",
            "productivity_preferences": "x" * 501,
        },
    )

    assert response.status_code == 400
    assert client.get("/api/settings").get_json()["data"]["settings"] == before


def test_predefined_theme_colors_are_accepted_by_backend_validation():
    client = create_app({"TESTING": True}).test_client()
    themes = {
        "classic": ("#4a5ed8", "#167f78"),
        "ocean": ("#126e82", "#965f00"),
        "forest": ("#26734d", "#8a5a00"),
        "sunset": ("#a33a66", "#994621"),
    }

    for theme, (primary, accent) in themes.items():
        response = client.put(
            "/api/settings",
            json={
                "appearance_mode": "light",
                "color_theme": theme,
                "primary_color": primary,
                "accent_color": accent,
                "default_calendar_view": "week",
                "productivity_preferences": "",
            },
        )
        assert response.status_code == 200
