import pytest

from backend.app import create_app
from backend.config import Config
from backend.extensions import db, socketio
from backend.models import User
from backend.realtime import emit_to_user
from backend.services.auth_service import SESSION_COOKIE_NAME, issue_app_session


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    TOKEN_ENCRYPTION_KEY = 'MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY='


@pytest.fixture
def app():
    app = create_app(TestConfig)

    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()


def _login(app, client, username):
    with app.app_context():
        user = User(username=username, access_token='local_test')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)
        user_id = user.id

    client.set_cookie(SESSION_COOKIE_NAME, token)
    return user_id


def test_socket_without_session_is_rejected(app):
    client = socketio.test_client(app)

    assert not client.is_connected()


def test_socket_receives_only_own_events(app):
    alice_client = app.test_client()
    alice_id = _login(app, alice_client, 'alice')
    bob_client = app.test_client()
    _login(app, bob_client, 'bob')

    alice_socket = socketio.test_client(app, flask_test_client=alice_client)
    bob_socket = socketio.test_client(app, flask_test_client=bob_client)
    assert alice_socket.is_connected()
    assert bob_socket.is_connected()

    with app.app_context():
        emit_to_user(alice_id, 'settings_updated', {'auto_mode': True})

    sent = alice_socket.get_received()
    assert [event['name'] for event in sent] == ['settings_updated']
    assert sent[0]['args'] == [{'auto_mode': True}]
    assert bob_socket.get_received() == []
