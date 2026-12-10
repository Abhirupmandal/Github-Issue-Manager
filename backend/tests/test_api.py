import pytest
from backend.app import create_app
from backend.config import Config
from backend.extensions import db
from backend.models import User
from backend.services.auth_service import issue_app_session


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    GEMINI_API_KEY = "test-key"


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


def test_health_check(client):
    response = client.get('/health')
    assert response.status_code == 200
    assert response.json['status'] == 'healthy'


def test_unauthorized_access(client):
    response = client.get('/api/issues')
    assert response.status_code == 401


def test_settings_initialization(app, client):
    with app.app_context():
        user = User(username='testuser', access_token='test-token')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)

    client.set_cookie('ia_token', token)
    response = client.get('/api/settings')
    assert response.status_code == 200
    assert response.json['auto_mode'] == False


def test_toggle_auto_mode(app, client):
    with app.app_context():
        user = User(username='testuser', access_token='test-token')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)

    client.set_cookie('ia_token', token)
    response = client.post('/api/settings/update', json={'auto_mode': True})
    assert response.status_code == 200
    assert response.json['auto_mode'] == True


def test_register_and_login(client):
    response = client.post('/auth/register', json={
        'email': 'smoke@example.com',
        'password': 'password123',
        'username': 'smokeuser'
    })
    assert response.status_code == 201
    assert 'username' in response.json
    assert 'token' not in response.json
    assert 'Set-Cookie' in response.headers

    response = client.post('/auth/login', json={
        'email': 'smoke@example.com',
        'password': 'password123'
    })
    assert response.status_code == 200
    assert 'username' in response.json
    assert 'token' not in response.json
    assert 'Set-Cookie' in response.headers


def test_auth_me_uses_cookie(app, client):
    with app.app_context():
        user = User(username='cookieuser', access_token='test-token')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)

    client.set_cookie('ia_token', token)
    response = client.get('/auth/me')
    assert response.status_code == 200
    assert response.json['username'] == 'cookieuser'


def test_logout_clears_cookie(app, client):
    with app.app_context():
        user = User(username='logoutuser', access_token='test-token')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)

    client.set_cookie('ia_token', token)
    response = client.post('/auth/logout')
    assert response.status_code == 200
    assert 'ia_token=;' in response.headers['Set-Cookie']
