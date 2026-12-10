import json
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from backend.app import create_app
from backend.config import Config
from backend.extensions import db
from backend.models import ChatMessage, User
from backend.services.auth_service import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_app_session

CSRF_TOKEN = 'test-csrf-token'
CSRF_HEADER = {'X-CSRF-Token': CSRF_TOKEN}
from backend.services.vector_service import vector_service


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    GEMINI_API_KEY = "test-key"
    GEMINI_MODEL = "gemini-test"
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
def local_user(app, client):
    with app.app_context():
        user = User(username='localuser', access_token='local_test')
        db.session.add(user)
        db.session.commit()
        token = issue_app_session(user)

    client.set_cookie(SESSION_COOKIE_NAME, token)
    client.set_cookie(CSRF_COOKIE_NAME, CSRF_TOKEN)
    return user


def _mock_client(text):
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = MagicMock(text=text)
    return mock_client


def test_analyze_issue_uses_genai_and_parses_json(app, client, local_user):
    payload = {
        'number': 42,
        'repo_full_name': 'owner/repo',
        'title': 'Crash on login',
        'body': 'The login page crashes.'
    }
    ai_text = json.dumps({
        'summary': 'Login crashes.',
        'label': 'bug',
        'priority': 'high',
        'confidence': 120,
        'rationale': 'The report names a crash.',
        'suggested_action': 'Reproduce the crash.'
    })

    with patch('backend.routes.api.genai.Client', return_value=_mock_client(ai_text)) as client_cls, \
            patch('backend.routes.api.vector_service.index_issue'):
        response = client.post('/api/analyze-issue', json=payload, headers=CSRF_HEADER)

    assert response.status_code == 200
    assert response.json['label'] == 'bug'
    assert response.json['confidence'] == 100
    client_cls.assert_called_once_with(api_key='test-key')

    call = client_cls.return_value.models.generate_content.call_args
    assert call.kwargs['model'] == 'gemini-test'
    assert 'Crash on login' in call.kwargs['contents']


def test_analyze_issue_rejects_malformed_json(app, client, local_user):
    payload = {
        'number': 43,
        'repo_full_name': 'owner/repo',
        'title': 'Broken',
        'body': 'Broken.'
    }

    with patch('backend.routes.api.genai.Client', return_value=_mock_client('not json')):
        response = client.post('/api/analyze-issue', json=payload, headers=CSRF_HEADER)

    assert response.status_code == 500
    assert response.json['error'] == 'AI returned malformed JSON'


def test_chat_command_uses_genai_and_saves_reply(app, client, local_user):
    ai_text = json.dumps({
        'response': 'No action needed.',
        'actions': [],
        'prediction': {'estimated_days': 1, 'confidence': 0.8, 'reasoning': 'Small task.'}
    })

    with patch('backend.routes.api.genai.Client', return_value=_mock_client(ai_text)) as client_cls:
        response = client.post('/api/chat-command', json={'command': 'What is open?'}, headers=CSRF_HEADER)

    assert response.status_code == 200
    assert response.json['response'] == 'No action needed.'
    assert response.json['executed'] == []
    assert response.json['prediction']['estimated_days'] == 1

    call = client_cls.return_value.models.generate_content.call_args
    assert call.kwargs['model'] == 'gemini-test'
    assert 'What is open?' in call.kwargs['contents']

    with app.app_context():
        assistant = ChatMessage.query.filter_by(role='assistant').first()
        assert assistant.content == 'No action needed.'


def test_chat_command_handles_markdown_fence(app, client, local_user):
    ai_text = '```json\n' + json.dumps({
        'response': 'Fenced reply.',
        'actions': []
    }) + '\n```'

    with patch('backend.routes.api.genai.Client', return_value=_mock_client(ai_text)):
        response = client.post('/api/chat-command', json={'command': 'hello'}, headers=CSRF_HEADER)

    assert response.status_code == 200
    assert response.json['response'] == 'Fenced reply.'


def test_embedding_uses_genai_embed_content():
    fake = MagicMock()
    fake.embeddings = [MagicMock(values=[0.1, 0.2, 0.3])]
    vector_service.client = MagicMock()
    vector_service.client.models.embed_content.return_value = fake

    result = vector_service.get_embedding('hello world')

    assert isinstance(result, np.ndarray)
    assert result.dtype == np.float32
    assert result.tolist() == pytest.approx([0.1, 0.2, 0.3])

    call = vector_service.client.models.embed_content.call_args
    assert call.kwargs['model'] == 'models/gemini-embedding-001'
    assert call.kwargs['contents'] == 'hello world'
    assert call.kwargs['config'].task_type == 'RETRIEVAL_DOCUMENT'


def test_embedding_returns_zero_vector_on_error():
    vector_service.client = MagicMock()
    vector_service.client.models.embed_content.side_effect = RuntimeError('offline')

    result = vector_service.get_embedding('hello world')

    assert isinstance(result, np.ndarray)
    assert result.shape == (768,)
    assert not result.any()
