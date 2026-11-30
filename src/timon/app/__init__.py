import secrets

from flask import Flask
from flask_socketio import SocketIO
from .config import Config

socketio = SocketIO()


def create_app(token: str | None = None, host: str = "127.0.0.1",
               port: int | None = None, auto_quit: float = 0):
    """The application, gated by ``token`` (see gate.py).

    No token given is a fresh one nobody knows, so an app built without
    thinking about it answers nobody rather than everybody; only an empty
    string turns the gate off, which is the test suite's business.
    ``auto_quit`` is how many seconds the server waits, once the last page
    has gone, before it exits; 0 is never.
    """
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config.update(
        TIMON_TOKEN=secrets.token_urlsafe(32) if token is None else token,
        TIMON_HOST=host,
        TIMON_PORT=port,
        TIMON_AUTO_QUIT=auto_quit,
    )
    socketio.init_app(app)

    from . import gate
    gate.install(app)

    with app.app_context():
        from . import routes, events
    return app
