import os

from flask import Flask
from flask_cors import CORS

from backend.extensions import db, socketio
from backend.config import Config
from backend.services.vector_service import vector_service


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    socketio.init_app(app)
    vector_service.init_app(app)

    frontend_url = (app.config.get('FRONTEND_URL') or 'http://localhost:5173').rstrip('/')
    secure_cookies = os.environ.get('FLASK_ENV', '').lower() == 'production'
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=secure_cookies,
        SESSION_COOKIE_SAMESITE='Lax',
        REMEMBER_COOKIE_HTTPONLY=True,
    )
    allowed_origins = os.environ.get('ALLOWED_ORIGINS', frontend_url).split(',')
    allowed_origins = [origin.strip() for origin in allowed_origins if origin.strip()]
    CORS(app, origins=allowed_origins, supports_credentials=True)

    from backend.routes.health import health_bp
    from backend.routes.auth import auth_bp
    from backend.routes.api import api_bp

    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(api_bp, url_prefix='/api')

    with app.app_context():
        db.create_all()

    return app


if __name__ == '__main__':
    app = create_app()

    debug = os.environ.get('FLASK_DEBUG', '').lower() in {'1', 'true', 'yes', 'on'}
    host = os.environ.get('FLASK_HOST', '127.0.0.1')
    port = int(os.environ.get('FLASK_PORT', '5000'))
    socketio.run(app, debug=debug, port=port, host=host, allow_unsafe_werkzeug=debug)