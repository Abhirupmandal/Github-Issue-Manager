import pytest

from backend.app import create_app
from backend.config import Config
from backend.extensions import db
from backend.models import AuthEvent, User
from backend.services.rate_limit import ai_limiter, login_email_limiter, login_ip_limiter


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    GEMINI_API_KEY = "test-key"
    TOKEN_ENCRYPTION_KEY = 'MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY='


@pytest.fixture(autouse=True)
def clear_limits():
    for limiter in (login_ip_limiter, login_email_limiter, ai_limiter):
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


def events(app):
    with app.app_context():
        return AuthEvent.query.order_by(AuthEvent.id).all()


def test_failed_login_is_recorded(app, client):
    response = client.post('/auth/login', json={'email': 'Guess@Example.com', 'password': 'wrong'})

    assert response.status_code == 401
    rows = events(app)
    assert [(row.event, row.email) for row in rows] == [('login_failed', 'guess@example.com')]
    assert rows[0].ip_address == '127.0.0.1'


def test_rate_limit_hit_is_recorded(app, client):
    login_email_limiter.limit = 1
    client.post('/auth/login', json={'email': 'guess@example.com', 'password': 'wrong'})

    response = client.post('/auth/login', json={'email': 'guess@example.com', 'password': 'wrong'})

    assert response.status_code == 429
    assert [row.event for row in events(app)] == ['login_failed', 'login_limited']


def test_successful_login_is_recorded(app, client):
    with app.app_context():
        user = User(email='person@example.com', username='person', access_token='local_test')
        user.set_password('right-password')
        db.session.add(user)
        db.session.commit()
        user_id = user.id

    response = client.post('/auth/login', json={'email': 'person@example.com', 'password': 'right-password'})

    assert response.status_code == 200
    assert [(row.event, row.user_id) for row in events(app)] == [('login_success', user_id)]
