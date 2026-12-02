"""The player and the server against a fake clock."""

import http.client
import http.server
import json
import threading
from collections.abc import Iterator

import pytest

from mycrab.bridge import HOST, MAX_BODY, Inbox, make_server, run
from mycrab.clock import Clock, ClockError
from mycrab.player import HOLD_S, REPEAT_S, Player
from mycrab.sessions import Activity, Session, SessionList, SessionPage, State, pages
from mycrab.stage import Pixels

NOW = 1_800_000_000.0


class FakeClock(Clock):
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail = False

    def _record(self, call: str) -> None:
        if self.fail:
            raise ClockError("offline")
        self.calls.append(call)

    def show(self, pixels: Pixels, seconds: int) -> None:
        self._record("show")

    def bring_to_front(self) -> None:
        self._record("front")

    def remove(self) -> None:
        self._record("remove")


def waiting(since: int = 5) -> SessionList:
    return SessionList(1, int(NOW) + 600, (Session("abc123", State.WAIT, since, "T"),))


def test_each_request_comes_to_the_front_once() -> None:
    clock = FakeClock()
    player = Player(clock)
    for n in range(10):
        player.tick(waiting(), NOW, 100 + n * 0.2)
    assert clock.calls.count("front") == 1
    player.tick(waiting(since=6), NOW, 103)
    assert clock.calls.count("front") == 2


def test_an_alert_is_tried_again_after_an_error() -> None:
    clock = FakeClock()
    player = Player(clock)
    clock.fail = True
    with pytest.raises(ClockError):
        player.tick(waiting(), NOW, 100)
    clock.fail = False
    player.tick(waiting(), NOW, 106)
    assert clock.calls == ["show", "front"]


def test_a_short_activity_stays_long_enough_to_be_seen() -> None:
    player = Player(FakeClock())

    def shown(kind: Activity, monotonic: float) -> Activity:
        session = Session("abc123", State.WORK, 5, "T")
        sessions = SessionList(1, int(NOW) + 600, (session,), {"abc123": (1, kind)})
        (page,) = pages(sessions, NOW)
        held = player._hold(page, monotonic)
        assert isinstance(held, SessionPage)
        return held.activity

    assert shown(Activity.THINK, 100) is Activity.THINK
    assert shown(Activity.READ, 100.5) is Activity.THINK
    assert shown(Activity.OTHER, 101) is Activity.THINK
    assert shown(Activity.READ, 100 + HOLD_S) is Activity.READ


def test_an_unchanged_picture_is_only_repeated_now_and_then() -> None:
    clock = FakeClock()
    player = Player(clock)
    # within one 1.6 s phase of the night scene nothing changes
    for monotonic in (100.0, 100.2, 100.4):
        player.tick(SessionList(), NOW, monotonic)
    assert clock.calls == ["show"]
    assert REPEAT_S > 1


def test_run_removes_the_app_at_the_end() -> None:
    clock, stop = FakeClock(), threading.Event()
    stop.set()
    run(clock, Inbox(), stop)
    assert clock.calls == ["remove"]


@pytest.fixture
def server() -> Iterator[tuple[Inbox, int]]:
    inbox = Inbox()
    httpd = make_server(inbox, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield inbox, httpd.server_port
    httpd.shutdown()
    httpd.server_close()


def patch(port: int, body: bytes) -> int:
    connection = http.client.HTTPConnection(HOST, port, timeout=5)
    connection.request("PATCH", "/api/v1/apps/ClaudeLimits/data", body)
    status = connection.getresponse().status
    connection.close()
    return status


def test_server_takes_a_valid_body(server: tuple[Inbox, int]) -> None:
    inbox, port = server
    entry = {"id": "abc123", "state": "work", "since": 1}
    body = {"sessions": {"seq": 1, "validUntil": 2, "list": [entry]}}
    assert patch(port, json.dumps(body).encode()) == 200
    assert [s.state for s in inbox.read().sessions] == [State.WORK]


@pytest.mark.parametrize("body", [b"", b"no json", b"[]", b"\xff", b"[" * 20_000])
def test_server_rejects_a_bad_body_and_keeps_its_state(
    server: tuple[Inbox, int], body: bytes
) -> None:
    inbox, port = server
    assert patch(port, body) == 400
    assert inbox.read() == SessionList()


def test_server_rejects_an_oversized_body(server: tuple[Inbox, int]) -> None:
    _, port = server
    connection = http.client.HTTPConnection(HOST, port, timeout=5)
    connection.putrequest("PATCH", "/")
    connection.putheader("Content-Length", str(MAX_BODY + 1))
    connection.endheaders()
    assert connection.getresponse().status == 400
    connection.close()


@pytest.mark.parametrize(
    ("answer", "ok"),
    [(b'{"code":200}', True), (b'{"code":500}', False), (b"[]", False), (b"x", False)],
)
def test_clock_accepts_only_code_200(answer: bytes, ok: bool) -> None:
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, format: str, *args: object) -> None:
            pass

    httpd = http.server.HTTPServer((HOST, 0), Handler)
    threading.Thread(target=httpd.handle_request, daemon=True).start()
    clock = Clock(f"{HOST}:{httpd.server_port}")
    if ok:
        clock.remove()
    else:
        with pytest.raises(ClockError):
            clock.remove()
    httpd.server_close()


def test_a_broken_answer_is_a_clock_error() -> None:
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            self.wfile.write(b"garbage\r\n\r\n")

        def log_message(self, format: str, *args: object) -> None:
            pass

    httpd = http.server.HTTPServer((HOST, 0), Handler)
    threading.Thread(target=httpd.handle_request, daemon=True).start()
    with pytest.raises(ClockError):
        Clock(f"{HOST}:{httpd.server_port}").remove()
    httpd.server_close()
