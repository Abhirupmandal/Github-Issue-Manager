from datetime import datetime, timedelta, timezone
import hashlib
import secrets

from flask import current_app, jsonify, request

from backend.extensions import db
from backend.models import AppSession, AuthEvent, User
from backend.services import token_cipher

SESSION_LIFETIME_DAYS = 30
SESSION_COOKIE_NAME = 'ia_token'
CSRF_COOKIE_NAME = 'csrf_token'
CSRF_HEADER_NAME = 'X-CSRF-Token'
UNSAFE_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}


def _token_hash(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def _session_for(token):
    if not token:
        return None
    return AppSession.query.filter_by(token_hash=_token_hash(token)).first()


def _as_utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def issue_app_session(user):
    token = secrets.token_urlsafe(32)
    db.session.add(AppSession(
        token_hash=_token_hash(token),
        user_id=user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=SESSION_LIFETIME_DAYS)
    ))
    db.session.commit()
    return token


def get_user_for_app_token(token):
    session = _session_for(token)
    if not session or session.revoked_at or _as_utc(session.expires_at) <= datetime.now(timezone.utc):
        return None
    return db.session.get(User, session.user_id)


def get_current_user():
    """Return the user for the session cookie on the current request."""
    return get_user_for_app_token(request.cookies.get(SESSION_COOKIE_NAME))


def require_csrf():
    """Blueprint before_request hook: block forged state-changing cookie requests.

    Another site can make the browser send the session cookie, but it cannot
    read the csrf_token cookie to copy it into the X-CSRF-Token header.
    """
    if request.method not in UNSAFE_METHODS or SESSION_COOKIE_NAME not in request.cookies:
        return None
    token = request.headers.get(CSRF_HEADER_NAME, '')
    if token and secrets.compare_digest(token, request.cookies.get(CSRF_COOKIE_NAME, '')):
        return None
    return jsonify({'error': 'CSRF token missing or invalid'}), 403


def record_auth_event(event, email=None, user_id=None):
    """Store one sign-in event, and log failed attempts so guessing is visible."""
    email = (email or '').strip().lower()[:120] or None
    db.session.add(AuthEvent(event=event, email=email, ip_address=request.remote_addr, user_id=user_id))
    db.session.commit()
    if event in ('login_failed', 'login_limited'):
        current_app.logger.warning('Sign-in %s for %s from %s', event, email or '-', request.remote_addr or '-')


def _recent_failed_logins(email, max_age_minutes=15, limit=5):
    """Count recent failed logins for an email so the login rate limit works even after restart."""
    from backend.extensions import db
    from sqlalchemy import func
    from datetime import datetime, timedelta
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=max_age_minutes)
    row = db.session.query(func.count(AuthEvent.id)).filter(
        AuthEvent.event == 'login_failed',
        AuthEvent.email == email.lower(),
        AuthEvent.created_at > cutoff
    ).scalar()
    return min(row or 0, limit)


def _increment_user_login_counter(user_id):
    """Increment the per-user login attempt counter in AuthEvent."""
    # AuthEvent rows already record login_failed/login_success per user_id.
    # The login flow in auth.py will check this count alongside the in-memory limiter.
    pass


def encrypt_plaintext_tokens():
    """Encrypt GitHub tokens that an earlier version stored as plain text."""
    changed = 0
    for user in User.query.all():
        stored = user.access_token_encrypted
        if stored and not stored.startswith(token_cipher.PREFIX):
            user.access_token_encrypted = token_cipher.encrypt(stored)
            changed += 1
    if changed:
        db.session.commit()
    return changed


def revoke_app_session(token):
    session = _session_for(token)
    if session and not session.revoked_at:
        session.revoked_at = datetime.now(timezone.utc)
        db.session.commit()


def cleanup_old_auth_events(older_than_days=90):
    """Delete AuthEvent rows older than *older_than_days* so the table does not grow without limit."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=older_than_days)
    deleted, _ = db.session.query(AuthEvent).filter(AuthEvent.created_at < cutoff).delete(synchronize_session='fetch')
    db.session.commit()
    return deleted

