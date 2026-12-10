"""Encrypt GitHub access tokens before they reach the database.

The key comes from TOKEN_ENCRYPTION_KEY. Without it, tokens are not stored,
so a copied database file does not hold usable GitHub credentials.
"""

from cryptography.fernet import Fernet, InvalidToken

PREFIX = 'enc:'

_fernet = None


class TokenCipherError(RuntimeError):
    pass


def configure(key):
    """Set the key used for tokens. A missing key turns encryption off."""
    global _fernet
    _fernet = Fernet(key) if key else None


def encrypt(value):
    if not value or value.startswith(PREFIX):
        return value
    if _fernet is None:
        raise TokenCipherError(
            'TOKEN_ENCRYPTION_KEY is not set, so the GitHub token cannot be stored.'
        )
    return PREFIX + _fernet.encrypt(value.encode()).decode()


def decrypt(value):
    if not value or not value.startswith(PREFIX):
        # A plain token written before encryption existed.
        return value
    if _fernet is None:
        raise TokenCipherError(
            'TOKEN_ENCRYPTION_KEY is not set, so the stored GitHub token cannot be read.'
        )
    try:
        return _fernet.decrypt(value[len(PREFIX):]).decode()
    except InvalidToken as exc:
        raise TokenCipherError(
            'TOKEN_ENCRYPTION_KEY does not match the key used for the stored GitHub token.'
        ) from exc
