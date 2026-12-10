from flask_sqlalchemy import SQLAlchemy
from flask_socketio import SocketIO

db = SQLAlchemy()
# Allowed origins are set from FRONTEND_URL/ALLOWED_ORIGINS in create_app.
socketio = SocketIO()
