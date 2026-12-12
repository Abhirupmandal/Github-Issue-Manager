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
from backend.services import rate_limit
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
        )


def create_app(config_class=Config):
    app = Flask(__name__, static_folder=None)

    app.config.from_object(config_class)
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # OAuth settings come from the environment so a missing value fails clearly.
    app.config.update(
        GITHUB_CLIENT_ID=os.environ.get('GITHUB_CLIENT_ID'),
        GITHUB_CLIENT_SECRET=os.environ.get('GITHUB_CLIENT_SECRET'),
        GITHUB_REDIRECT_URI=os.environ.get('GITHUB_REDIRECT_URI'),
        FRONTEND_URL=os.environ.get('FRONTEND_URL', 'http://localhost:5173'),
    )

    if app.config.get('TRUST_PROXY'):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)

    token_cipher.configure(app.config.get('TOKEN_ENCRYPTION_KEY'))

    db.init_app(app)
    rate_limit.init_app(app)
    socketio.init_app(app, cors_allowed_origins=app.config['ALLOWED_ORIGINS'] if 'ALLOWED_ORIGINS' in app.config else None)
    register_socket_handlers()
    vector_service.init_app(app)
    CORS(app, origins=app.config.get('ALLOWED_ORIGINS', ['http://localhost:5173']), supports_credentials=True)

    if app.config.get('AUTO_CREATE_SCHEMA'):
        with app.app_context():
            db.create_all()

    if app.config.get('AUTO_ENCRYPT_PLAIN_TOKENS', True):
        with app.app_context():
            encrypt_plaintext_tokens()

    from backend.routes.health import health_bp
    from backend.routes.api import api_bp
    from backend.routes.auth import auth_bp
    from backend.routes.security import security_bp

    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(security_bp, url_prefix='/security')

    check_production_config(app)

    return app


if __name__ == '__main__':
    app = create_app()

    debug = os.environ.get('FLASK_DEBUG', '').lower() in {'1', 'true', 'yes', 'on'}
    host = os.environ.get('FLASK_HOST', '127.0.0.1')
    port = int(os.environ.get('FLASK_PORT', '5000'))
    socketio.run(app, debug=debug, port=port, host=host, allow_unsafe_werkzeug=debug)
