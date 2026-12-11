from flask import Blueprint, jsonify, request, redirect, current_app, session
import requests
import uuid
import secrets
from urllib.parse import urlencode
from backend.extensions import db
from backend.models import User
from backend.services.rate_limit import login_ip_limiter, login_email_limiter, login_user_limiter
from backend.services.auth_service import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    SESSION_LIFETIME_DAYS,
    get_current_user,
    issue_app_session,
    record_auth_event,
    require_csrf,
    revoke_app_session,
)

auth_bp = Blueprint('auth', __name__)
auth_bp.before_request(require_csrf)

GITHUB_AUTH_URL = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
GITHUB_USER_URL = "https://api.github.com/user"
SESSION_MAX_AGE = SESSION_LIFETIME_DAYS * 24 * 60 * 60


def _cookie_options():
    return {
        'path': '/',
        'samesite': current_app.config['SESSION_COOKIE_SAMESITE'],
        'secure': current_app.config['SESSION_COOKIE_SECURE'],
    }


def _set_session_cookie(response, token):
    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        httponly=True,
        max_age=SESSION_MAX_AGE,
        **_cookie_options(),
    )
    return _set_csrf_cookie(response)


def _set_csrf_cookie(response):
    # Not HttpOnly: the frontend reads it and echoes it in the X-CSRF-Token header.
    response.set_cookie(
        CSRF_COOKIE_NAME,
        secrets.token_urlsafe(32),
        max_age=SESSION_MAX_AGE,
        **_cookie_options(),
    )
    return response


def _clear_session_cookie(response):
    for name in (SESSION_COOKIE_NAME, CSRF_COOKIE_NAME):
        response.delete_cookie(name, **_cookie_options())
    return response


@auth_bp.route('/github')
def github_login():
    client_id = current_app.config['GITHUB_CLIENT_ID']
    if not client_id:
        return jsonify({'error': 'GitHub OAuth is not configured. Set GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET in .env.'}), 503
    redirect_uri = current_app.config['GITHUB_REDIRECT_URI']
    if not redirect_uri:
        return jsonify({'error': 'GITHUB_REDIRECT_URI is not set in .env.'}), 503
    state = secrets.token_urlsafe(32)
    session['github_oauth_state'] = state
    auth_url = f"{GITHUB_AUTH_URL}?{urlencode({'client_id': client_id, 'redirect_uri': redirect_uri, 'scope': 'user:email repo security_events', 'state': state})}"
    return jsonify({'url': auth_url})


@auth_bp.route('/github/start')
def github_start():
    """Redirect the browser to GitHub's authorize page.

    Use this endpoint for a normal page navigation. The JSON form of
    /auth/github is for fetch calls that need the state value first.
    """
    client_id = current_app.config['GITHUB_CLIENT_ID']
    redirect_uri = current_app.config['GITHUB_REDIRECT_URI']
    if not client_id or not redirect_uri:
        return jsonify({'error': 'GitHub OAuth is not configured. Set GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET and GITHUB_REDIRECT_URI in .env.'}), 503
    state = secrets.token_urlsafe(32)
    session['github_oauth_state'] = state
    auth_url = f"{GITHUB_AUTH_URL}?{urlencode({'client_id': client_id, 'redirect_uri': redirect_uri, 'scope': 'user:email repo security_events', 'state': state})}"
    return redirect(auth_url)


@auth_bp.route('/callback')
def github_callback():
    code = request.args.get('code')
    if not code:
        return jsonify({'error': 'No code provided'}), 400

    expected_state = session.pop('github_oauth_state', None)
    if not expected_state or not secrets.compare_digest(expected_state, request.args.get('state', '')):
        return jsonify({'error': 'Invalid OAuth state. Start the GitHub sign-in flow again.'}), 400

    token_response = requests.post(
        GITHUB_TOKEN_URL,
        headers={"Accept": "application/json"},
        data={
            "client_id": current_app.config['GITHUB_CLIENT_ID'],
            "client_secret": current_app.config['GITHUB_CLIENT_SECRET'],
            "code": code,
            "redirect_uri": current_app.config['GITHUB_REDIRECT_URI']
        },
        timeout=15
    )

    token_data = token_response.json()
    access_token = token_data.get('access_token')

    if not access_token:
        return jsonify({'error': 'Failed to obtain access token', 'details': token_data}), 401

    user_response = requests.get(
        GITHUB_USER_URL,
        headers={"Authorization": f"token {access_token}"},
        timeout=15
    )
    if not user_response.ok:
        return jsonify({'error': 'GitHub could not verify the signed-in account'}), 401
    user_data = user_response.json()

    user = User.query.filter_by(github_id=str(user_data['id'])).first()
    if not user:
        user = User(
            github_id=str(user_data['id']),
            username=user_data['login'],
            name=user_data.get('name'),
            email=user_data.get('email'),
            avatar_url=user_data.get('avatar_url'),
            access_token=access_token
        )
        db.session.add(user)
    else:
        user.access_token = access_token
        user.username = user_data['login']
        user.avatar_url = user_data.get('avatar_url')

    db.session.commit()
    record_auth_event('login_success', email=user.email, user_id=user.id)

    app_token = issue_app_session(user)
    frontend_url = current_app.config['FRONTEND_URL'].rstrip('/')
    fragment = urlencode({'username': user.username})
    response = redirect(f"{frontend_url}/repos#{fragment}")
    return _set_session_cookie(response, app_token)


@auth_bp.route('/logout', methods=['POST'])
def logout():
    revoke_app_session(request.cookies.get(SESSION_COOKIE_NAME))
    return _clear_session_cookie(jsonify({'message': 'Logged out successfully'}))


@auth_bp.route('/me')
def get_me():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    response = jsonify({
        'username': user.username,
        'name': user.name,
        'avatar_url': user.avatar_url,
        'email': user.email,
        'is_trial': user.is_trial,
    })
    # Give sessions created before CSRF protection a token, so writes keep working.
    if CSRF_COOKIE_NAME not in request.cookies:
        _set_csrf_cookie(response)
    return response


@auth_bp.route('/register', methods=['POST'])
def register():
    data = request.json
    email = data.get('email')
    password = data.get('password')
    username = data.get('username')

    if not email or not password or not username:
        return jsonify({'error': 'Missing required fields'}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({'error': 'Email already exists'}), 400

    if User.query.filter_by(username=username).first():
        return jsonify({'error': 'Username already exists'}), 400

    user = User(email=email, username=username)
    user.set_password(password)

    user.access_token = f"local_{uuid.uuid4().hex}"

    db.session.add(user)
    db.session.commit()

    app_token = issue_app_session(user)
    response = jsonify({
        'message': 'User registered successfully',
        'username': user.username
    })
    return _set_session_cookie(response, app_token), 201


@auth_bp.route('/login', methods=['POST'])
def login():
    data = request.json
    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({'error': 'Email and password required'}), 400

    email_key = str(email).strip().lower()
    if not login_ip_limiter.allow(request.remote_addr) or not login_email_limiter.allow(email_key) or not login_user_limiter.allow(email_key):
        record_auth_event('login_limited', email=email_key)
        return jsonify({'error': 'Too many sign-in attempts. Try again later.'}), 429

    user = User.query.filter_by(email=email).first()

    if not user or not user.check_password(password):
        record_auth_event('login_failed', email=email_key, user_id=user.id if user else None)
        return jsonify({'error': 'Invalid email or password'}), 401

    if not user.access_token:
        user.access_token = f"local_{uuid.uuid4().hex}"
        db.session.commit()
    record_auth_event('login_success', email=user.email, user_id=user.id)
    app_token = issue_app_session(user)
    response = jsonify({
        'username': user.username,
        'name': user.name,
        'avatar_url': user.avatar_url,
        'is_trial': user.is_trial
    })
    return _set_session_cookie(response, app_token)
