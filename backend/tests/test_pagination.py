from unittest.mock import MagicMock, patch

import pytest

from backend.app import create_app
from backend.config import Config
from backend.extensions import db
from backend.models import Repository, User
from backend.services.auth_service import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_app_session


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    GEMINI_API_KEY = "test-key"
    TOKEN_ENCRYPTION_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="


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


def _login(app, client, username, token="ghp_test"):
    with app.app_context():
        user = User(username=username, access_token=token)
        db.session.add(user)
        db.session.commit()
        user_id = user.id
        session_token = issue_app_session(user)
    client.set_cookie(SESSION_COOKIE_NAME, session_token)
    client.set_cookie(CSRF_COOKIE_NAME, "csrf")
    return user_id


def test_security_alerts_accumulate_pages(app, client):
    user_id = _login(app, client, "secuser")
    with app.app_context():
        repo = Repository(user_id=user_id, github_repo_id="1", name="repo", full_name="owner/repo", is_monitored=True)
        db.session.add(repo)
        db.session.commit()

    page1 = MagicMock(status_code=200)
    page1.json.return_value = [{}] * 100
    page1.headers = {"Link": 'rel="next"'}
    page2 = MagicMock(status_code=200)
    page2.json.return_value = [{}] * 50
    page2.headers = {}

    with patch("backend.routes.api.github_request", side_effect=[page1, page2]):
        response = client.get("/api/security/alerts?source=dependabot")
    assert response.status_code == 200
    assert response.json["repositories"][0]["count"] == 150
    assert response.json["repositories"][0]["truncated"] is False
    assert len(response.json["alerts"]) == 150


def test_security_alerts_truncated_at_cap(app, client):
    user_id = _login(app, client, "secuser2")
    with app.app_context():
        repo = Repository(user_id=user_id, github_repo_id="2", name="repo2", full_name="owner/repo2", is_monitored=True)
        db.session.add(repo)
        db.session.commit()

    pages = []
    for _ in range(5):
        p = MagicMock(status_code=200)
        p.json.return_value = [{}] * 100
        p.headers = {"Link": 'rel="next"'}
        pages.append(p)

    with patch("backend.routes.api.github_request", side_effect=pages):
        response = client.get("/api/security/alerts?source=dependabot")
    assert response.status_code == 200
    assert response.json["repositories"][0]["truncated"] is True
    assert len(response.json["alerts"]) == 500


def test_org_stats_paginates_repos(app, client):
    _login(app, client, "orguser")
    repos = [{"name": f"r{i}", "full_name": f"org/r{i}", "open_issues_count": 1,
              "stargazers_count": 0, "updated_at": None, "pushed_at": None} for i in range(150)]

    with patch("backend.routes.api.fetch_pages", return_value=(repos, None)):
        response = client.get("/api/orgs/myorg/stats")
    assert response.status_code == 200
    assert response.json["total_repos"] == 150


def test_activity_paginates_events(app, client):
    _login(app, client, "evtuser")
    events = [{"id": str(i), "type": "PushEvent", "repo": {"name": "owner/repo"},
               "created_at": "2026-12-11T00:00:00Z"} for i in range(30)]

    with patch("backend.routes.api.fetch_pages", return_value=(events, None)):
        response = client.get("/api/activity")
    assert response.status_code == 200
    assert len(response.json) == 30
