from datetime import datetime, timedelta
import hashlib
import secrets

from backend.extensions import db
from backend.models import AppSession, User


def _token_hash(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def issue_app_session(user, lifetime_days=30):
    prefix = 'local_' if (user.access_token or '').startswith('local_') else 'ia_'
    token = prefix + secrets.token_urlsafe(32)
    session = AppSession(
        token_hash=_token_hash(token),
        user_id=user.id,
        expires_at=datetime.utcnow() + timedelta(days=lifetime_days)
    )
    db.session.add(session)
    db.session.commit()
    return token


def get_user_for_app_token(token):
    if not token:
        return None
    session = AppSession.query.filter_by(token_hash=_token_hash(token)).first()
    now = datetime.utcnow()
    if session and (session.revoked_at or session.expires_at <= now):
        return None
    if session:
        return db.session.get(User, session.user_id)

    # Preserve legacy local/demo sessions during rollout. A GitHub provider
    # credential is deliberately never accepted as an application session.
    legacy_user = User.query.filter_by(access_token=token).first()
    if legacy_user and not legacy_user.github_id:
        return legacy_user
    return None


def revoke_app_session(token):
    if not token:
        return False
    session = AppSession.query.filter_by(token_hash=_token_hash(token)).first()
    if not session:
        legacy_user = User.query.filter_by(access_token=token).first()
        if not legacy_user or legacy_user.github_id:
            return False
        session = AppSession(
            token_hash=_token_hash(token),
            user_id=legacy_user.id,
            created_at=datetime.utcnow(),
            expires_at=datetime.utcnow(),
            revoked_at=datetime.utcnow()
        )
        db.session.add(session)
        db.session.commit()
        return True
    if session.revoked_at:
        return False
    session.revoked_at = datetime.utcnow()
    db.session.commit()
    return True
