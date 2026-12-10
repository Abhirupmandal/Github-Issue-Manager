from flask_socketio import join_room

from backend.extensions import socketio
from backend.services.auth_service import get_current_user


def user_room(user_id):
    return f'user_{user_id}'


def emit_to_user(user_id, event, payload):
    """Send an event only to the sockets of one user."""
    socketio.emit(event, payload, to=user_room(user_id))


def register_socket_handlers():
    @socketio.on('connect')
    def handle_connect():
        # The browser sends the HttpOnly session cookie with the handshake.
        user = get_current_user()
        if not user:
            return False
        join_room(user_room(user.id))
