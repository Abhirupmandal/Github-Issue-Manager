import pytest

from backend.app import create_app
from backend.config import Config
from backend.extensions import db
from backend.models import User
from backend.services.auth_service import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_app_session

CSRF_TOKEN = 'test-csrf-token'


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    GEMINI_API_KEY = "test-key"
    TOKEN_ENCRYPTION_KEY = 'MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY='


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
        user = User(username='csrfuser', access_token='local_test')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)

    client.set_cookie(SESSION_COOKIE_NAME, token)
    client.set_cookie(CSRF_COOKIE_NAME, CSRF_TOKEN)
    return client


def test_write_without_token_is_rejected(session_client):
    response = session_client.post('/api/settings/update', json={'auto_mode': True})

    assert response.status_code == 403


def test_write_with_wrong_token_is_rejected(session_client):
    response = session_client.post(
        '/api/settings/update',
        json={'auto_mode': True},
        headers={'X-CSRF-Token': 'wrong'},
    )

    assert response.status_code == 403


def test_write_with_matching_token_is_allowed(session_client):
    response = session_client.post(
        '/api/settings/update',
        json={'auto_mode': True},
        headers={'X-CSRF-Token': CSRF_TOKEN},
    )

    assert response.status_code == 200
    assert response.json['auto_mode'] is True


def test_read_does_not_need_token(session_client):
    assert session_client.get('/api/settings').status_code == 200


def test_logout_needs_token_and_keeps_session_without_it(session_client):
    assert session_client.post('/auth/logout').status_code == 403
    assert session_client.get('/auth/me').status_code == 200

    response = session_client.post('/auth/logout', headers={'X-CSRF-Token': CSRF_TOKEN})

    assert response.status_code == 200
    assert session_client.get('/auth/me').status_code == 401


def test_register_sets_csrf_cookie(client):
    response = client.post('/auth/register', json={
        'email': 'csrf@example.com',
        'password': 'password123',
        'username': 'csrfuser2',
    })

    assert response.status_code == 201
    assert client.get_cookie(CSRF_COOKIE_NAME)


def test_me_gives_old_sessions_a_csrf_token(app, client):
    with app.app_context():
        user = User(username='oldsession', access_token='local_test')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)

    client.set_cookie(SESSION_COOKIE_NAME, token)

    response = client.get('/auth/me')

    assert response.status_code == 200
    assert CSRF_COOKIE_NAME in response.headers['Set-Cookie']
