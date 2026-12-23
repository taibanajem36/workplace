import pytest
from flask import Flask


@pytest.fixture
def anonymous_clients():
    pass


@pytest.fixture(autouse=True)
def signed_in_client_for_existing_tests(monkeypatch, request):
    if "anonymous_clients" in request.fixturenames:
        return
    original = Flask.test_client

    def test_client(app, *args, **kwargs):
        client = original(app, *args, **kwargs)
        app.extensions["accounts"]["test-user"] = {
            "password_hash": "",
            "state": app.extensions["application_state"],
        }
        with client.session_transaction() as browser_session:
            browser_session["username"] = "test-user"
            browser_session["preferences_complete"] = True
        return client

    monkeypatch.setattr(Flask, "test_client", test_client)