"""Start the development server with the keys from .env.

Usage: python backend/start_dev.py
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / '.env')

# A key missing from .env falls back to a generated secret, which breaks
# logins after a restart. Fail with a clear message instead.
missing = [name for name in ('SECRET_KEY', 'TOKEN_ENCRYPTION_KEY') if not os.environ.get(name)]
missing_github = [
    name for name in ('GITHUB_CLIENT_ID', 'GITHUB_CLIENT_SECRET', 'GITHUB_REDIRECT_URI')
    if not os.environ.get(name)
]
if missing_github:
    print('Warning: GitHub sign-in will not work. Not set in .env: ' + ', '.join(missing_github))

if missing:
    raise SystemExit('Missing in .env: ' + ', '.join(missing))

from backend.app import create_app  # noqa: E402
from backend.extensions import socketio  # noqa: E402

app = create_app()

debug = os.environ.get('FLASK_DEBUG', '1').lower() in {'1', 'true', 'yes', 'on'}
host = os.environ.get('FLASK_HOST', '127.0.0.1')
port = int(os.environ.get('FLASK_PORT', '5000'))
socketio.run(app, debug=debug, port=port, host=host, allow_unsafe_werkzeug=debug)
