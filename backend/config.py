import os
import secrets
from dotenv import load_dotenv

load_dotenv()

FLASK_ENV = os.environ.get('FLASK_ENV', '').lower()


class Config:
    IS_PRODUCTION = FLASK_ENV == 'production'
    # Set behind a reverse proxy so the login limit uses the real client address.
    TRUST_PROXY = os.environ.get('TRUST_PROXY', '').lower() in {'1', 'true', 'yes', 'on'}
    # Tests and local runs get an empty database without a migration step.
    # Alembic turns this off, so migrations own the schema.
    AUTO_CREATE_SCHEMA = True
    SECRET_KEY = os.environ.get('SECRET_KEY') or secrets.token_urlsafe(32)
    # True only when SECRET_KEY came from the environment, not the random fallback.
    SECRET_KEY_FROM_ENV = bool(os.environ.get('SECRET_KEY'))
    basedir = os.path.abspath(os.path.dirname(__file__))
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', 'sqlite:///' + os.path.join(basedir, 'instance', 'issue_agent.db'))
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    GITHUB_CLIENT_ID = os.environ.get('GITHUB_CLIENT_ID')
    GITHUB_CLIENT_SECRET = os.environ.get('GITHUB_CLIENT_SECRET')
    GITHUB_REDIRECT_URI = os.environ.get('GITHUB_REDIRECT_URI')
    FRONTEND_URL = os.environ.get('FRONTEND_URL', 'http://localhost:5173')
    SESSION_COOKIE_SECURE = IS_PRODUCTION
    TOKEN_ENCRYPTION_KEY = os.environ.get('TOKEN_ENCRYPTION_KEY')
    
    # Login and AI counters. "sqlite" keeps them in one file so a restart
    # keeps them and every worker shares one count. "memory" is per process.
    RATE_LIMIT_STORE = os.environ.get('RATE_LIMIT_STORE', 'sqlite')
    RATE_LIMIT_DB_PATH = os.environ.get('RATE_LIMIT_DB_PATH', '')

    GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY')
    GEMINI_MODEL = os.environ.get('GEMINI_MODEL', 'gemini-3.5-flash-lite')
