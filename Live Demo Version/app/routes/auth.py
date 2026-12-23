import re

from flask import current_app, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from app.initial_records import load_initial_records
from app.routes import api_blueprint
from app.state import ApplicationState


def _error(message, status):
    return jsonify(success=False, data=None, error={"code": "authentication_error", "message": message}), status


def get_authenticated_account():
    account = current_app.extensions["accounts"].get(session.get("username"))
    if account is None or session.get("auth_version", 0) != account.get("auth_version", 0):
        return None
    return account


def _credentials():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None
    username = payload.get("username")
    password = payload.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        return None
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.-]{3,40}", username) or not 8 <= len(password) <= 128:
        return None
    return username, password


@api_blueprint.post("/auth/register")
def register():
    credentials = _credentials()
    if credentials is None:
        return _error("Use a 3-40 character username and a password of 8-128 characters.", 400)
    username, password = credentials
    password_hash = generate_password_hash(password)
    with current_app.extensions["accounts_lock"]:
        accounts = current_app.extensions["accounts"]
        if username in accounts:
            return _error("That username is already in use.", 409)
        accounts[username] = {"password_hash": password_hash, "state": ApplicationState()}
    session.clear()
    session["username"] = username
    try:
        load_initial_records()
    except Exception:
        with current_app.extensions["accounts_lock"]:
            del accounts[username]
        session.clear()
        raise
    return jsonify(success=True, data={"username": username, "preferences_complete": False}, error=None), 201


@api_blueprint.post("/auth/login")
def login():
    credentials = _credentials()
    if credentials is None:
        return _error("Invalid username or password.", 401)
    username, password = credentials
    with current_app.extensions["accounts_lock"]:
        account = current_app.extensions["accounts"].get(username)
        if account is None or not check_password_hash(account["password_hash"], password):
            return _error("Invalid username or password.", 401)
        session.clear()
        session["username"] = username
        session["auth_version"] = account.get("auth_version", 0)
    return jsonify(success=True, data={"username": username, "preferences_complete": False}, error=None)


@api_blueprint.get("/auth/session")
def auth_session():
    username = session.get("username")
    if get_authenticated_account() is None:
        session.clear()
        return jsonify(success=True, data={"username": None, "preferences_complete": False}, error=None)
    return jsonify(success=True, data={"username": username, "preferences_complete": bool(session.get("preferences_complete"))}, error=None)


@api_blueprint.put("/auth/password")
def change_password():
    with current_app.extensions["accounts_lock"]:
        account = get_authenticated_account()
        if account is None:
            return _error("Please sign in.", 401)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return _error("Enter your current password and a new password of 8-128 characters.", 400)
        current_password = payload.get("current_password")
        new_password = payload.get("new_password")
        if (not isinstance(current_password, str) or not 1 <= len(current_password) <= 128
                or not isinstance(new_password, str) or not 8 <= len(new_password) <= 128):
            return _error("Enter your current password and a new password of 8-128 characters.", 400)
        if not check_password_hash(account["password_hash"], current_password):
            return _error("Current password is incorrect.", 400)
        account["password_hash"] = generate_password_hash(new_password)
        account["auth_version"] = account.get("auth_version", 0) + 1
        session["auth_version"] = account["auth_version"]
    return jsonify(success=True, data={}, error=None)


@api_blueprint.post("/auth/logout")
def logout():
    session.clear()
    return jsonify(success=True, data={}, error=None)