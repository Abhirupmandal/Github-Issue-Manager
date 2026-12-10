import json
from unittest.mock import MagicMock, patch

import pytest

from backend.app import create_app
from backend.config import Config
from backend.extensions import db
from backend.models import User
from backend.services.auth_service import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_app_session
from backend.services.rate_limit import RateLimiter, ai_limiter, login_email_limiter, login_ip_limiter

CSRF_HEADER = {'X-CSRF-Token': 'test-csrf-token'}


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    GEMINI_API_KEY = "test-key"
    TOKEN_ENCRYPTION_KEY = 'MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY='


@pytest.fixture(autouse=True)
def clear_limits():
    limiters = (login_ip_limiter, login_email_limiter, ai_limiter)
    saved = [(limiter, limiter.limit) for limiter in limiters]
    for limiter in limiters:
        limiter.reset()
    yield
    for limiter, limit in saved:
        limiter.limit = limit
        limiter.reset()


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


@pytest.fixture
def session_client(app, client):
    with app.app_context():
        user = User(username='limituser', access_token='local_test')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)

    client.set_cookie(SESSION_COOKIE_NAME, token)
    client.set_cookie(CSRF_COOKIE_NAME, 'test-csrf-token')
    return client


def test_limiter_allows_up_to_the_limit():
    limiter = RateLimiter(limit=2, window_seconds=60, clock=lambda: 0)

    assert limiter.allow('key')
    assert limiter.allow('key')
    assert not limiter.allow('key')


def test_limiter_forgets_hits_after_the_window():
    now = [0]
    limiter = RateLimiter(limit=1, window_seconds=60, clock=lambda: now[0])
    assert limiter.allow('key')

    now[0] = 61

    assert limiter.allow('key')


def test_limiter_counts_each_key_on_its_own():
    limiter = RateLimiter(limit=1, window_seconds=60, clock=lambda: 0)
    assert limiter.allow('first')

    assert limiter.allow('second')


def test_login_is_limited_per_email(client):
    login_email_limiter.limit = 2

    for _ in range(2):
        response = client.post('/auth/login', json={'email': 'guess@example.com', 'password': 'wrong'})
        assert response.status_code == 401

    response = client.post('/auth/login', json={'email': 'guess@example.com', 'password': 'wrong'})
    assert response.status_code == 429
    assert 'Too many sign-in attempts' in response.json['error']


def test_login_limit_does_not_block_another_email(client):
    login_email_limiter.limit = 1
    client.post('/auth/login', json={'email': 'guess@example.com', 'password': 'wrong'})

    response = client.post('/auth/login', json={'email': 'other@example.com', 'password': 'wrong'})

    assert response.status_code == 401


def test_ai_endpoint_stops_after_the_limit(session_client):
    ai_limiter.limit = 1
    payload = {'number': 7, 'repo_full_name': 'owner/repo', 'title': 'Crash', 'body': 'It crashes.'}
    ai_text = json.dumps({
        'summary': 'Crash on load.',
        'label': 'bug',
        'priority': 'high',
        'confidence': 80,
        'rationale': 'The report names a crash.',
        'suggested_action': 'Reproduce it.',
    })
    gemini = MagicMock()
    gemini.models.generate_content.return_value = MagicMock(text=ai_text)

    with patch('backend.routes.api.genai.Client', return_value=gemini) as client_cls, \
            patch('backend.routes.api.vector_service.index_issue'):
        first = session_client.post('/api/analyze-issue', json=payload, headers=CSRF_HEADER)
        second = session_client.post('/api/analyze-issue', json=payload, headers=CSRF_HEADER)

    assert first.status_code == 200
    assert second.status_code == 429
    assert client_cls.call_count == 1
