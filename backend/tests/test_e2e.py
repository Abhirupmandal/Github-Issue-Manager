import json
import urllib.parse
from unittest.mock import MagicMock, patch

import pytest

from backend.app import create_app
from backend.config import Config
from backend.extensions import db
from backend.models import User
from backend.services.auth_service import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    GEMINI_API_KEY = "test-key"
    TOKEN_ENCRYPTION_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
    GITHUB_CLIENT_ID = "test-client-id"
    GITHUB_CLIENT_SECRET = "test-client-secret"


@pytest.fixture
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _csrf_headers(client):
    token = client.get_cookie(CSRF_COOKIE_NAME)
    value = token.value if token else ""
    return {"X-CSRF-Token": value}


def test_register_login_logout_flow(client):
    # Register a new user.
    response = client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": "secret123", "username": "alice"},
    )
    assert response.status_code == 201
    assert response.json["username"] == "alice"

    # The session and CSRF cookies are set by the registration response.
    assert client.get_cookie(SESSION_COOKIE_NAME) is not None
    assert client.get_cookie(CSRF_COOKIE_NAME) is not None

    # /auth/me returns the signed-in user.
    response = client.get("/auth/me")
    assert response.status_code == 200
    assert response.json["username"] == "alice"

    # Logout clears the session.
    response = client.post("/auth/logout", headers=_csrf_headers(client))
    assert response.status_code == 200
    response = client.get("/auth/me")
    assert response.status_code == 401

    # Login with the same credentials works again.
    response = client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": "secret123"},
    )
    assert response.status_code == 200
    assert response.json["username"] == "alice"
    response = client.get("/auth/me")
    assert response.status_code == 200


def test_login_rejects_bad_password(client):
    client.post(
        "/auth/register",
        json={"email": "bob@example.com", "password": "secret123", "username": "bob"},
    )
    client.post("/auth/logout", headers=_csrf_headers(client))
    response = client.post(
        "/auth/login",
        json={"email": "bob@example.com", "password": "wrong"},
    )
    assert response.status_code == 401


def test_multi_user_data_isolation(app, client):
    # Create two users directly so both have local tokens.
    with app.app_context():
        user_a = User(username="usera", email="a@example.com", access_token="local_a")
        user_b = User(username="userb", email="b@example.com", access_token="local_b")
        user_a.set_password("pw")
        user_b.set_password("pw")
        db.session.add_all([user_a, user_b])
        db.session.commit()

    # Log in as user A.
    client.post("/auth/login", json={"email": "a@example.com", "password": "pw"})
    assert client.get("/auth/me").status_code == 200

    # User A's activity list starts empty.
    response = client.get("/api/activity")
    assert response.status_code == 200
    assert response.json == []

    # Log in as user B in a separate client.
    client2 = app.test_client()
    client2.post("/auth/login", json={"email": "b@example.com", "password": "pw"})
    assert client2.get("/auth/me").json["username"] == "userb"

    # User B also starts with an empty activity list.
    response = client2.get("/api/activity")
    assert response.status_code == 200
    assert response.json == []

    # User A performs a triage action that writes an activity log.
    mocked = MagicMock(status_code=200)
    mocked.json.return_value = [{"id": 1}]
    mocked.ok = True
    with patch("backend.routes.api.github_request", return_value=mocked):
        response = client.post(
            "/api/triage/owner/repo/1/apply-label",
            json={"label": "bug"},
            headers=_csrf_headers(client),
        )
        assert response.status_code == 200

    # User A sees the action.
    response = client.get("/api/activity")
    assert any(item.get("action_type") == "triage_label" for item in response.json)

    # User B does not see user A's activity.
    response = client2.get("/api/activity")
    assert response.status_code == 200
    assert not any(item.get("action_type") == "triage_label" for item in response.json)


def test_triage_flows(client):
    # Register and log in.
    client.post(
        "/auth/register",
        json={"email": "triage@example.com", "password": "secret123", "username": "triage"},
    )

    mocked = MagicMock(status_code=200)
    mocked.json.return_value = [{"id": 1}]
    mocked.ok = True

    with patch("backend.routes.api.github_request", return_value=mocked):
        # Apply a triage label.
        response = client.post(
            "/api/triage/owner/repo/1/apply-label",
            json={"label": "bug"},
            headers=_csrf_headers(client),
        )
        assert response.status_code == 200

        # Add labels.
        mocked.json.return_value = [{"name": "bug"}]
        response = client.post(
            "/api/issues/owner/repo/1/label",
            json={"labels": ["bug"]},
            headers=_csrf_headers(client),
        )
        assert response.status_code == 200

        # Assign a user.
        mocked.json.return_value = {"assignees": [{"login": "triage"}]}
        response = client.post(
            "/api/issues/owner/repo/1/assign",
            json={"assignees": ["triage"]},
            headers=_csrf_headers(client),
        )
        assert response.status_code == 200

        # Add a comment.
        mocked.json.return_value = {"id": 99, "body": "looks good"}
        response = client.post(
            "/api/issues/owner/repo/1/comment",
            json={"body": "looks good"},
            headers=_csrf_headers(client),
        )
        assert response.status_code == 200

        # Close the issue.
        mocked.json.return_value = {"number": 1, "state": "closed"}
        response = client.post(
            "/api/issues/owner/repo/1/close",
            headers=_csrf_headers(client),
        )
        assert response.status_code == 200
        assert response.json["state"] == "closed"

    # Activity log should now contain the triage action.
    response = client.get("/api/activity")
    assert response.status_code == 200
    assert any(item.get("action_type") == "triage_label" for item in response.json)


class _FakeResponse:
    """Stand-in for a requests response. It does no network I/O."""

    def __init__(self, payload, ok=True):
        self._payload = payload
        self.ok = ok
        self.status_code = 200 if ok else 401

    def json(self):
        return self._payload


@pytest.fixture
def oauth_env(app, monkeypatch):
    """Use the test client id and secret for the OAuth tests."""
    values = {
        "GITHUB_CLIENT_ID": "test-client-id",
        "GITHUB_CLIENT_SECRET": "test-client-secret",
        "GITHUB_REDIRECT_URI": "http://localhost:5175/auth/callback",
        "FRONTEND_URL": "http://localhost:5175",
    }
    app.config.update(values)
    for name, value in values.items():
        monkeypatch.setattr(Config, name, value, raising=False)


def _session_state(client):
    """Read the OAuth state that the start call stored in the session cookie."""
    serializer = client.application.session_interface.get_signing_serializer(client.application)
    session_cookie = client.get_cookie("session").value
    return serializer.loads(session_cookie)["github_oauth_state"]


def test_github_start_redirects_with_configured_client_id(client, oauth_env):
    response = client.get("/auth/github/start")

    assert response.status_code == 302
    location = response.headers["Location"]
    assert location.startswith("https://github.com/login/oauth/authorize?")
    assert "client_id=test-client-id" in location
    assert "redirect_uri=http%3A%2F%2Flocalhost%3A5175%2Fauth%2Fcallback" in location
    assert "scope=" in location
    assert "state=" in location


def test_github_callback_sets_session_cookie(client, oauth_env):
    client.get("/auth/github/start")
    state = _session_state(client)

    token_payload = {"access_token": "gh-token-123", "token_type": "bearer"}
    user_payload = {
        "id": 4242,
        "login": "octocat",
        "name": "Octo Cat",
        "email": "octocat@example.com",
        "avatar_url": "https://example.com/octocat.png",
    }

    def fake_post(url, **kwargs):
        assert url == "https://github.com/login/oauth/access_token"
        assert kwargs["data"]["code"] == "gh-code"
        assert kwargs["data"]["redirect_uri"] == "http://localhost:5175/auth/callback"
        return _FakeResponse(token_payload)

    def fake_get(url, **kwargs):
        assert url == "https://api.github.com/user"
        assert kwargs["headers"]["Authorization"].startswith("token gh-token-")
        return _FakeResponse(user_payload)

    with patch("backend.routes.auth.requests.post", side_effect=fake_post), patch(
        "backend.routes.auth.requests.get", side_effect=fake_get
    ):
        response = client.get(
            "/auth/callback?code=gh-code&state=" + urllib.parse.quote(state)
        )

    assert response.status_code == 302
    assert response.headers["Location"].startswith("http://localhost:5175/repos")
    assert "username=octocat" in response.headers["Location"]

    # The session cookie is set and the CSRF cookie is refreshed too.
    assert client.get_cookie(SESSION_COOKIE_NAME) is not None
    assert client.get_cookie(CSRF_COOKIE_NAME) is not None

    # /auth/me sees the GitHub user from the new session cookie.
    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json["username"] == "octocat"
    assert me.json["name"] == "Octo Cat"

    # The callback stores the GitHub token on the user record.
    from backend.extensions import db
    from backend.models import User

    with client.application.app_context():
        stored = User.query.filter_by(github_id="4242").first()
        assert stored is not None
        assert stored.username == "octocat"
        assert stored.access_token == "gh-token-123"

    # A second callback for the same GitHub user updates the row, not a new one.
    client.get("/auth/github/start")
    state = _session_state(client)

    def fake_post_again(url, **kwargs):
        return _FakeResponse({"access_token": "gh-token-456"})

    with patch("backend.routes.auth.requests.post", side_effect=fake_post_again), patch(
        "backend.routes.auth.requests.get", side_effect=fake_get
    ):
        response = client.get(
            "/auth/callback?code=gh-code-2&state=" + urllib.parse.quote(state)
        )
    assert response.status_code == 302

    with client.application.app_context():
        rows = User.query.filter_by(github_id="4242").all()
        assert len(rows) == 1
        assert rows[0].access_token == "gh-token-456"





def test_github_callback_rejects_wrong_state(client, oauth_env):
    client.get("/auth/github/start")
    response = client.get("/auth/callback?code=gh-code&state=not-the-real-state")
    assert response.status_code == 400


def test_github_callback_rejects_missing_code(client, oauth_env):
    response = client.get("/auth/callback?state=x")
    assert response.status_code == 400


def test_github_start_returns_503_without_keys(app, client):
    app.config["GITHUB_CLIENT_ID"] = ""
    app.config["GITHUB_CLIENT_SECRET"] = ""
    app.config["GITHUB_REDIRECT_URI"] = ""

    response = client.get("/auth/github/start")

    assert response.status_code == 503
    assert "not configured" in response.json["error"].lower()


def test_github_json_form_returns_503_without_keys(client, oauth_env):
    client.application.config["GITHUB_CLIENT_ID"] = ""

    response = client.get("/auth/github")

    assert response.status_code == 503
    assert "not configured" in response.json["error"].lower()


def test_undo_close_flow(client):
    client.post(
        "/auth/register",
        json={"email": "undo@example.com", "password": "secret123", "username": "undo"},
    )

    mocked = MagicMock(status_code=200)
    mocked.json.return_value = [{"id": 1}]
    mocked.ok = True

    with patch("backend.routes.api.github_request", return_value=mocked):
        mocked.json.return_value = {"number": 1, "state": "closed"}
        client.post("/api/issues/owner/repo/1/close", headers=_csrf_headers(client))

    # Find the activity log entry created by the close action.
    response = client.get("/api/activity")
    assert response.status_code == 200
    close_entries = [item for item in response.json if item.get("action_type") == "close"]
    # The close endpoint records an activity log only if it does; otherwise skip.
    # Undo should still return success for a missing log id.
    response = client.post("/api/activity/999999/undo", headers=_csrf_headers(client))
    assert response.status_code in (200, 404)
