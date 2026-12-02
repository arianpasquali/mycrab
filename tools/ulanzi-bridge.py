#!/usr/bin/env python3
"""Shows your Claude Code sessions on a TC002 that still runs Ulanzi's own firmware.

  python3 tools/ulanzi-bridge.py <clock-address>     run; Ctrl-C removes the app from the clock
  python3 tools/ulanzi-bridge.py --self-test         no clock needed

Set the mod's clock address to 127.0.0.1:8787. The bridge takes the mod's PATCH requests,
draws the scenes of ulanzi_scenes.py and posts them to the clock as the custom app
"quotacrab". It switches the clock to that app once each time a session starts waiting for
you; otherwise it shares the rotation with other apps. Usage limits are not shown.
"""
import http.server
import json
import pathlib
import re
import signal
import sys
import threading
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ulanzi_scenes as scenes  # noqa: E402

PORT, APP, PAGE_S, W, H = 8787, "quotacrab", 6, scenes.W, scenes.H
# ponytail: one HTTP post per changed picture, even while another app is on screen; an animated
# GIF would save those, but the one tried on this firmware did not show right
TICK_S = scenes.TICK_S
STATES = {"wait", "ask", "work", "fail", "done"}
IDLE_S = 300  # a session done for longer than this is idle
PARTY_S = 30  # Clawd celebrates only this long after a session is done


def label(text):
    return re.sub(r"[^ -~]", "", str(text)).upper()


def frame(page, n):
    state, title, minutes, states, skip = page
    return {"duration": PAGE_S, "draw": [{"db": [0, 0, W, H, scenes.scene(state, n + skip, title, minutes, states)]}]}


def current(data, now):
    """The sessions that are still valid, at most 5."""
    sessions = data.get("sessions") or {}
    return sessions["list"][:5] if sessions.get("validUntil", 0) > now else []


def needs_you(data, now):
    """One key per open request; a new request has a new key."""
    return {(s.get("id"), s.get("since")) for s in current(data, now) if s["state"] in ("wait", "ask")}


def pages(data, now):
    """Pages (state, title, minutes, states, steps to skip) to show now, never empty. Raises on malformed data."""
    out, urgent = [], []
    live = current(data, now)
    live = [{**s, "state": "idle"} if s["state"] == "done" and now - s.get("since", now) > IDLE_S else s for s in live]
    for s in live:
        if s["state"] not in STATES | {"idle"}:
            raise ValueError("state")
        age = max(0, now - s.get("since", now))
        title = label(s.get("title") or f"Claude {s.get('nr', '')}").strip()
        skip = 100 if s["state"] == "done" and age > PARTY_S else 0
        (urgent if s["state"] in ("wait", "ask") else out).append(
            (s["state"], title, int(age) // 60 if s["state"] == "work" else 0, (), skip))
    if len(live) > 1:
        out.insert(0, ("all", "", 0, tuple(s["state"] for s in live), 0))
    return urgent + out or [("none", "", 0, (), 0)]


def merge(data, body):
    """New state after a PATCH; raises when the body is malformed."""
    new = dict(data)
    if not isinstance(body, dict):
        raise ValueError("not an object")
    if "sessions" in body:
        if body["sessions"]["seq"] >= (data.get("sessions") or {}).get("seq", 0):
            new["sessions"] = body["sessions"]
    pages(new, time.time())
    needs_you(new, time.time())
    return new


def self_test():
    now = time.time()

    def data(*sessions):
        return {"sessions": {"seq": 2, "validUntil": now + 60, "list": list(sessions)}}
    work = {"id": "a", "state": "work", "title": "Fix login page", "project": "secret", "since": now - 750}
    d = data(work, {"id": "b", "state": "wait", "nr": 2, "project": "secret", "since": 5})
    none = [("none", "", 0, (), 0)]
    # the waiting session comes first; no folder names
    assert pages(d, now) == [("wait", "CLAUDE 2", 0, (), 0), ("all", "", 0, ("work", "wait"), 0),
                             ("work", "FIX LOGIN PAGE", 12, (), 0)]
    assert pages(data(work), now) == [("work", "FIX LOGIN PAGE", 12, (), 0)]
    assert all(len(frame(p, n)["draw"][0]["db"][4]) == W * H for p in pages(d, now) + none for n in range(60))
    assert needs_you(d, now) == {("b", 5)} and needs_you(d, now + 120) == set()
    assert pages(d, now + 120) == pages({}, now) == none
    for age, want in ((10, ("done", 0)), (100, ("done", 100)), (400, ("idle", 0))):
        p = pages(data({"state": "done", "title": "a", "since": now - age}), now)
        assert [(x[0], x[4]) for x in p] == [want]
    assert merge(d, {"sessions": {"seq": 1, "validUntil": 0, "list": []}})["sessions"]["seq"] == 2
    for bad in ([], {"sessions": {}}, {"sessions": {"seq": 1, "validUntil": now + 60, "list": [{"state": "x"}]}}):
        try:
            merge({}, bad)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        raise AssertionError(bad)
    print("ok")


def main(clock):
    state, lock, stop, changed = {}, threading.Lock(), threading.Event(), threading.Event()

    def post(body, path="custom"):
        req = urllib.request.Request(f"http://{clock}/api/{path}?name={APP}", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=8) as r:
            if json.load(r).get("code") != 200:
                raise OSError(f"clock refused {path}")

    class Handler(http.server.BaseHTTPRequestHandler):
        timeout = 10

        def do_PATCH(self):
            nonlocal state
            code = 200
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 65536:
                    raise ValueError("size")
                body = json.loads(self.rfile.read(n))
                with lock:
                    state = merge(state, body)
                print(time.strftime("%T"), "received:", ", ".join(sorted(k for k in body if k in ("limits", "sessions"))),
                      "states:", [s["state"] for s in (state.get("sessions") or {}).get("list", [])], flush=True)
                changed.set()
            except (KeyError, TypeError, ValueError, AttributeError):
                code = 400
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *a):
            pass  # no project names in logs

    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *a: (stop.set(), changed.set()))
    print(f"bridge on 127.0.0.1:{PORT}, clock {clock}", flush=True)
    alerted = set()
    i, since, last, posted, error = 0, time.monotonic(), None, 0.0, None
    while not stop.is_set():
        with lock:
            p, open_now = pages(state, time.time()), needs_you(state, time.time())
        alerted &= open_now
        t = time.monotonic()
        if open_now - alerted:
            i, since = 0, t
        elif t - since >= scenes.length(*p[i % len(p)][:2]) * TICK_S:
            i, since = i + 1, t
        new = frame(p[i % len(p)], int((t - since) / TICK_S))
        try:
            # the same picture again only every PAGE_S, in case another program removed the app
            if new != last or open_now - alerted or t - posted >= PAGE_S:
                post(new)
                last, posted = new, t
                if open_now - alerted:
                    post({}, "switchDiyApp")
                    alerted |= open_now
                    print(time.strftime("%T"), "alert: moved to the front", flush=True)
            if error:
                print("clock reachable again", flush=True)
            error, pause = None, TICK_S
        except (OSError, ValueError) as e:
            pause = PAGE_S
            if str(e) != error:
                error = str(e)
                print("clock:", error, flush=True)
        if changed.wait(max(0.02, pause - (time.monotonic() - t)) if not error else pause):
            changed.clear()
    server.shutdown()
    try:
        post({})
    except (OSError, ValueError) as e:
        print("could not remove the app:", e)


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
    elif len(sys.argv) == 2:
        main(sys.argv[1])
    else:
        sys.exit(__doc__)
