"""Takes the mod's requests on this computer and keeps the clock up to date."""

import http.server
import json
import logging
import threading
import time

from mycrab import scenes
from mycrab.clock import Clock, ClockError
from mycrab.player import Player
from mycrab.sessions import MalformedError, SessionList

HOST, PORT = "127.0.0.1", 8787
MAX_BODY = 65_536
RETRY_S = 6
MIN_PAUSE_S = 0.02

log = logging.getLogger(__name__)


class Inbox:
    """The newest sessions, shared by the request threads and the player loop."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions = SessionList()
        self.changed = threading.Event()

    def take(self, body: object) -> SessionList:
        with self._lock:
            self._sessions = sessions = self._sessions.updated(body)
        self.changed.set()
        return sessions

    def read(self) -> SessionList:
        with self._lock:
            return self._sessions


def make_server(inbox: Inbox, port: int = PORT) -> http.server.ThreadingHTTPServer:
    class Handler(http.server.BaseHTTPRequestHandler):
        timeout = 10

        def do_PATCH(self) -> None:
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= MAX_BODY:
                    raise MalformedError("body size")
                body = json.loads(self.rfile.read(size))
                sessions = inbox.take(body)
            except (ValueError, RecursionError):  # bad numbers, JSON, text encoding or content
                self._answer(400)
                return
            if "sessions" in body:
                log.info("received: %s", [str(s.state) for s in sessions.sessions])
            self._answer(200)

        def _answer(self, status: int) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, format: str, *args: object) -> None:
            """No request log."""

    return http.server.ThreadingHTTPServer((HOST, port), Handler)


def run(clock: Clock, inbox: Inbox, stop: threading.Event) -> None:
    """Plays until `stop` is set (set inbox.changed too, to wake it), then removes the app."""
    player = Player(clock)
    problem = ""
    while not stop.is_set():
        started = time.monotonic()
        try:
            player.tick(inbox.read(), time.time(), started)
        except ClockError as error:
            if str(error) != problem:
                problem = str(error)
                log.warning("clock: %s", problem)
            pause: float = RETRY_S
        else:
            if problem:
                log.info("clock reachable again")
            problem = ""
            pause = max(MIN_PAUSE_S, scenes.TICK_S - (time.monotonic() - started))
        if inbox.changed.wait(pause):
            inbox.changed.clear()
    try:
        clock.remove()
    except ClockError as error:
        log.warning("could not remove the app: %s", error)
