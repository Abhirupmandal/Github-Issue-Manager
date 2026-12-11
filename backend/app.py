import json
import os
import uuid

from flask import Flask, redirect, request
from flask_cors import CORS
from sqlalchemy import inspect
from werkzeug.middleware.proxy_fix import ProxyFix

from backend.extensions import db, socketio
from backend.config import Config
from backend.realtime import register_socket_handlers
from backend.services import token_cipher
from backend.services.auth_service import encrypt_plaintext_tokens
from backend.services.vector_service import vector_service


def check_production_config(app):
    """Refuse to start in production without the keys that sessions and tokens need."""
    if not app.config.get('IS_PRODUCTION'):
        return
    missing = []
    if not app.config.get('TOKEN_ENCRYPTION_KEY'):
        missing.append('TOKEN_ENCRYPTION_KEY')
    if not app.config.get('SECRET_KEY_FROM_ENV'):
        # The random fallback changes on every restart and is not shared between workers.
        missing.append('SECRET_KEY')
    if missing:
        raise RuntimeError(
            'Refusing to start in production: set ' + ' and '.join(missing)
            + ' in the environment. Without these keys, logins and GitHub sign-in fail.'
        )


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    check_production_config(app)
    if app.config.get('TRUST_PROXY'):
        # One trusted proxy adds X-Forwarded-For, so request.remote_addr is the client.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)
    elif app.config.get('IS_PRODUCTION'):
        app.logger.warning(
            'TRUST_PROXY is off. Behind a reverse proxy, the login rate limit '
            'counts every user under the proxy address. Set TRUST_PROXY=1.'
        )

    frontend_url = (app.config.get('FRONTEND_URL') or 'http://localhost:5173').rstrip('/')
    if app.config.get('IS_PRODUCTION'):
        app.config.update(
            SESSION_COOKIE_HTTPONLY=True,
            SESSION_COOKIE_SAMESITE='Strict',
            SESSION_COOKIE_SECURE=True,
        )
        # HSTS: tell browsers to only connect over HTTPS for the next year.
        # includeSubDomains means all subdomains are also HTTPS-only.
        # preload means the browser will add this site to its HSTS list.
    else:
        app.config.update(
            SESSION_COOKIE_HTTPONLY=True,
            SESSION_COOKIE_SAMESITE='Lax',
        )
        # Minimal security headers in development so the pattern is visible.
        if app.config.get('FLASK_DEBUG') != '1':
            @app.after_request
            def dev_headers(response):
                response.headers['X-Content-Type-Options'] = 'nosniff'
                response.headers['X-Frame-Options'] = 'DENY'
                response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
                return response
    allowed_origins = os.environ.get('ALLOWED_ORIGINS', frontend_url).split(',')
    allowed_origins = [origin.strip() for origin in allowed_origins if origin.strip()]

    token_cipher.configure(app.config.get('TOKEN_ENCRYPTION_KEY'))

    db.init_app(app)
    socketio.init_app(app, cors_allowed_origins=allowed_origins)
    register_socket_handlers()
    vector_service.init_app(app)
    CORS(app, origins=allowed_origins, supports_credentials=True)

    # Security headers: set on every response when IS_PRODUCTION=True
    if app.config.get('IS_PRODUCTION'):
        @app.after_request
        def set_security_headers(response):
            # HSTS: tell browsers to only connect over HTTPS for the next year.
            # includeSubDomains means all subdomains are also HTTPS-only.
            # preload means the browser will add this site to its HSTS list.
            response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
            # CSP: restrict sources to our own origins and trusted CDNs.
            # We use 'unsafe-inline' only for inline scripts needed by the legacy UI;
            # move inline scripts to external files for a stricter policy.
            response.headers['Content-Security-Policy-Report-Only'] = (
                "default-src 'self';\ "
                "script-src 'self' 'unsafe-inline';\ "
                "style-src 'self' 'unsafe-inline';\ "
                "img-src 'self' data: https:;\ "
                "connect-src 'self' https://api.github.com;\ "
                "font-src 'self';\ "
                "frame-ancestors 'none';\ "
                "base-uri 'self';\ "
                "form-action 'self'"
            )
            # Also set regular CSP as fallback for browsers that don't support report-only.
            response.headers['Content-Security-Policy'] = (
                "default-src 'self';\ "
                "script-src 'self' 'unsafe-inline';\ "
                "style-src 'self' 'unsafe-inline';\ "
                "img-src 'self' data: https:;\ "
                "connect-src 'self' https://api.github.com;\ "
                "font-src 'self';\ "
                "frame-ancestors 'none';\ "
                "base-uri 'self';\ "
                "form-action 'self'"
            )
            # Prevent MIME-type sniffing.
            response.headers['X-Content-Type-Options'] = 'nosniff'
            # Block the page from being embedded in frames (clickjacking protection).
            response.headers['X-Frame-Options'] = 'DENY'
            # Control referrer information sent to other sites.
            response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
            # Request ID for incident correlation across logs.
            response.headers['X-Request-ID'] = str(uuid.uuid4())
            return response
    
    
    from backend.routes.health import health_bp
    from backend.routes.auth import auth_bp
    from backend.routes.api import api_bp
    from backend.routes.security import security_bp

    # Redirect HTTP to HTTPS in production.
    if app.config.get('IS_PRODUCTION'):
        @app.before_request
        def https_redirect():
            if not request.url.startswith('https://') and not request.path.startswith('/health'):
                url = request.url.replace('http://', 'https://', 1)
                code = 302
                return redirect(url, code=code)

    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(security_bp, url_prefix='/security')


    with app.app_context():
        if app.config.get('AUTO_CREATE_SCHEMA'):
            db.create_all()
        # Replace plain tokens left by older versions, once a key is set.
        # Skip when the user table is missing, for example before a migration.
        if app.config.get('TOKEN_ENCRYPTION_KEY') and inspect(db.engine).has_table('user'):
            encrypt_plaintext_tokens()

    return app


if __name__ == '__main__':
    app = create_app()

    debug = os.environ.get('FLASK_DEBUG', '').lower() in {'1', 'true', 'yes', 'on'}
    host = os.environ.get('FLASK_HOST', '127.0.0.1')
    port = int(os.environ.get('FLASK_PORT', '5000'))
    socketio.run(app, debug=debug, port=port, host=host, allow_unsafe_werkzeug=debug)