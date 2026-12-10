from datetime import datetime, timedelta, timezone
import hashlib
import secrets

from backend.extensions import db
from backend.models import AppSession, User

SESSION_LIFETIME_DAYS = 30


def _token_hash(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def _as_utc(value):
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def issue_app_session(user, lifetime_days=SESSION_LIFETIME_DAYS):
    token = secrets.token_urlsafe(32)
    session = AppSession(
        token_hash=_token_hash(token),
        user_id=user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=lifetime_days)
    )
    db.session.add(session)
    db.session.commit()
    return token


def get_user_for_app_token(token):
    if not token:
        return None
    session = AppSession.query.filter_by(token_hash=_token_hash(token)).first()
    now = datetime.now(timezone.utc)
    if session and (_as_utc(session.revoked_at) or _as_utc(session.expires_at) <= now):
        return None
    if session:
        return db.session.get(User, session.user_id)
    return None


def revoke_app_session(token):
    if not token:
        return False
    session = AppSession.query.filter_by(token_hash=_token_hash(token)).first()
    if not session:
        return False
    if session.revoked_at:
        return False
    session.revoked_at = datetime.now(timezone.utc)
    db.session.commit()
    return True
