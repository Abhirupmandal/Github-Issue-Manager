import pytest
from cryptography.fernet import Fernet

from backend.app import create_app
from backend.config import Config
from backend.extensions import db
from backend.models import User
from backend.services import token_cipher
from backend.services.auth_service import encrypt_plaintext_tokens

TOKEN = 'ghp_secret123'
KEY = 'MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY='


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    TOKEN_ENCRYPTION_KEY = KEY


@pytest.fixture
def app():
    app = create_app(TestConfig)

    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()


@pytest.fixture(autouse=True)
def encryption_key():
    token_cipher.configure(KEY)


def test_token_is_stored_encrypted():
    user = User(username='cipheruser', access_token=TOKEN)

    assert user.access_token == TOKEN
    assert user.access_token_encrypted.startswith('enc:')
    assert TOKEN not in user.access_token_encrypted


def test_token_survives_a_second_write():
    user = User(username='cipheruser', access_token=TOKEN)
    user.access_token = user.access_token

    assert user.access_token == TOKEN
    assert 'enc:' not in user.access_token_encrypted[4:]


def test_legacy_plain_token_is_read():
    user = User(username='legacyuser')
    user.access_token_encrypted = TOKEN

    assert user.access_token == TOKEN


def test_missing_key_refuses_to_store_a_token():
    token_cipher.configure(None)
    user = User(username='nokey')

    with pytest.raises(token_cipher.TokenCipherError):
        user.access_token = TOKEN


def test_wrong_key_is_reported():
    user = User(username='wrongkey', access_token=TOKEN)
    stored = user.access_token_encrypted
    token_cipher.configure(Fernet.generate_key().decode())
    user.access_token_encrypted = stored

    with pytest.raises(token_cipher.TokenCipherError):
        user.access_token


def test_empty_token_stays_empty():
    user = User(username='notoken')

    assert user.access_token is None


def test_startup_encrypts_plain_tokens(app):
    with app.app_context():
        user = User(username='oldsession', access_token=TOKEN)
        db.session.add(user)
        db.session.commit()
        user.access_token_encrypted = TOKEN
        db.session.commit()

        assert encrypt_plaintext_tokens() == 1
        db.session.refresh(user)

        assert user.access_token_encrypted.startswith('enc:')
        assert user.access_token == TOKEN
