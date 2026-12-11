import json
from unittest.mock import MagicMock, patch

import pytest
from backend.app import create_app
from backend.config import Config
from backend.extensions import db
from backend.models import IssueAnalysis, Repository, User
from backend.services.auth_service import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_app_session

CSRF_TOKEN = 'test-csrf-token'
CSRF_HEADER = {'X-CSRF-Token': CSRF_TOKEN}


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

    client.set_cookie(SESSION_COOKIE_NAME, token)
    client.set_cookie(CSRF_COOKIE_NAME, CSRF_TOKEN)
    response = client.get('/api/settings')
    assert response.status_code == 200
    assert response.json['auto_mode'] == False


def test_toggle_auto_mode(app, client):
    with app.app_context():
        user = User(username='testuser', access_token='test-token')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)

    client.set_cookie(SESSION_COOKIE_NAME, token)
    client.set_cookie(CSRF_COOKIE_NAME, CSRF_TOKEN)
    response = client.post('/api/settings/update', json={'auto_mode': True}, headers=CSRF_HEADER)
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
    }, headers={'X-CSRF-Token': client.get_cookie(CSRF_COOKIE_NAME).value})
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

    client.set_cookie(SESSION_COOKIE_NAME, token)
    client.set_cookie(CSRF_COOKIE_NAME, CSRF_TOKEN)
    response = client.get('/auth/me')
    assert response.status_code == 200
    assert response.json['username'] == 'cookieuser'


def test_logout_clears_cookie(app, client):
    with app.app_context():
        user = User(username='logoutuser', access_token='test-token')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)

    client.set_cookie(SESSION_COOKIE_NAME, token)
    client.set_cookie(CSRF_COOKIE_NAME, CSRF_TOKEN)
    response = client.post('/auth/logout', headers=CSRF_HEADER)
    assert response.status_code == 200
    cleared = '; '.join(response.headers.getlist('Set-Cookie'))
    assert f'{SESSION_COOKIE_NAME}=;' in cleared
    assert f'{CSRF_COOKIE_NAME}=;' in cleared


def test_csp_report_returns_204(client):
    response = client.post('/security/csp-report', json={
        'csp-report': {'violated-directive': 'script-src', 'document-uri': 'https://example.com'}
    })
    assert response.status_code == 204


def test_issues_validates_per_page(app, client):
    with app.app_context():
        user = User(username='ghuser', access_token='ghp_test')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)

    mocked = MagicMock(status_code=200)
    mocked.json.return_value = []
    with patch('backend.routes.api.github_request', return_value=mocked) as gr:
        client.set_cookie(SESSION_COOKIE_NAME, token)
        client.set_cookie(CSRF_COOKIE_NAME, CSRF_TOKEN)
        response = client.get('/api/issues?per_page=200&page=2')
        assert response.status_code == 200
        assert gr.call_args.kwargs['params']['per_page'] == 100
        assert gr.call_args.kwargs['params']['page'] == 2

        response = client.get('/api/issues?per_page=abc')
        assert response.status_code == 200
        assert gr.call_args.kwargs['params']['per_page'] == 30


def _create_user(app, username, access_token='local_test'):
    with app.app_context():
        user = User(username=username, access_token=access_token)
        db.session.add(user)
        db.session.commit()
        return user.id, issue_app_session(user)


def _login(client, token):
    client.set_cookie(SESSION_COOKIE_NAME, token)
    client.set_cookie(CSRF_COOKIE_NAME, CSRF_TOKEN)


def test_two_users_can_monitor_the_same_repository(app, client):
    user_a_id, token_a = _create_user(app, 'usera')
    user_b_id, token_b = _create_user(app, 'userb')

    github_response = MagicMock(ok=True)
    github_response.json.return_value = {
        'name': 'repo',
        'full_name': 'owner/repo',
        'description': 'Shared repository'
    }

    with patch('backend.routes.api.github_request', return_value=github_response):
        _login(client, token_a)
        first = client.post('/api/repos/select', json={'repo_ids': [123]}, headers=CSRF_HEADER)
        _login(client, token_b)
        second = client.post('/api/repos/select', json={'repo_ids': [123]}, headers=CSRF_HEADER)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json['added'] == 1
    assert second.json['added'] == 1

    with app.app_context():
        rows = Repository.query.filter_by(github_repo_id='123').all()
        assert len(rows) == 2
        assert {row.user_id for row in rows} == {user_a_id, user_b_id}


def test_analysis_cache_is_scoped_to_each_user(app, client):
    user_a_id, token_a = _create_user(app, 'usera')
    user_b_id, token_b = _create_user(app, 'userb')
    payload = {
        'number': 77,
        'repo_full_name': 'owner/repo',
        'title': 'Crash on save',
        'body': 'The save button crashes.'
    }
    ai_text = json.dumps({
        'summary': 'Save crashes.',
        'label': 'bug',
        'priority': 'high',
        'confidence': 80,
        'rationale': 'The report names a crash.',
        'suggested_action': 'Reproduce the crash.'
    })
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = MagicMock(text=ai_text)

    with patch('backend.routes.api.genai.Client', return_value=mock_client) as client_cls, \
            patch('backend.routes.api.vector_service.index_issue'):
        _login(client, token_a)
        first = client.post('/api/analyze-issue', json=payload, headers=CSRF_HEADER)
        cached = client.post('/api/analyze-issue', json=payload, headers=CSRF_HEADER)
        _login(client, token_b)
        other_user = client.post('/api/analyze-issue', json=payload, headers=CSRF_HEADER)

    assert first.status_code == 200
    assert first.json.get('cached') is None
    assert cached.status_code == 200
    assert cached.json['cached'] is True
    assert other_user.status_code == 200
    assert other_user.json.get('cached') is None
    # User A used the cache; user B called the model again.
    assert client_cls.return_value.models.generate_content.call_count == 2

    with app.app_context():
        rows = IssueAnalysis.query.filter_by(issue_number=77, repo_full_name='owner/repo').all()
        assert len(rows) == 2
        assert {row.user_id for row in rows} == {user_a_id, user_b_id}
