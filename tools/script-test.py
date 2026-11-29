#!/usr/bin/env python3
"""Checks the ClaudeLimits script v2 on a real AWTRIX NG clock (writes test data to it).

  python3 tools/script-test.py <clock-address> [--app ClaudeLimitsTest] [--keep]

Installs script/ClaudeLimits.be under a test name the mod never sends to, then checks pages,
layout, colours, bar, time left, paging, sessions, the "waits for you" page, jumps and the
behaviour without data, by reading the clock's screen, app list and log. At the end it deletes
the test app (unless --keep). Exit 0 when every check passes. Takes about 8 minutes.
"""
import argparse
import json
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import payload as P  # noqa: E402

FAILS = []
W = 52
LABEL, NAME, WHITE, DIM, PACE = 0xA8A8A8, 0xE0E0E0, 0xFFFFFF, 0x808080, 0x8080FF
TRACK, TINT = 0x202020, 0x3A1C06
STAGE = {0x40E040, 0xFFD030, 0xFF8020, 0xFF3020, 0xFF2010}
RIGHT_OK = STAGE | {LABEL, NAME, WHITE, DIM, PACE, TRACK, TINT}
CLAWD_OK = {0xFF7A3C, 0x40C8FF, 0xC8C8FF, 0xE0E0E0, 0xFFFFFF}
WEEK = 604800


def api(base, method, path, body=None):
    data, headers = None, {}
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        headers["Content-Type"] = "text/plain" if isinstance(body, bytes) else "application/json"
    req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as r:
        text = r.read().decode()
    return json.loads(text) if text else None


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""), flush=True)
    if not ok:
        FAILS.append(name)


class Clock:
    def __init__(self, base, app):
        self.base, self.app = base, app

    def data(self, **kw):
        api(self.base, "PATCH", f"/apps/{self.app}/data", kw)
        time.sleep(1.0)

    def config(self, **kw):
        api(self.base, "PATCH", f"/apps/{self.app}/config", kw)
        time.sleep(1.0)

    def show(self, wait=1.3):
        api(self.base, "PUT", "/apps/active", {"name": self.app})
        time.sleep(wait)

    def away(self):
        api(self.base, "PUT", "/apps/active", {"name": "Time"})
        time.sleep(0.8)

    def px(self):
        p = api(self.base, "GET", "/display/screen")["pixels"]
        return [c if isinstance(c, int) else int(str(c).lstrip("#"), 16) for c in p]

    def entry(self):
        return next((a for a in api(self.base, "GET", "/apps") if a["name"] == self.app), {})

    def current(self):
        return api(self.base, "GET", "/device").get("currentApp")

    def jumps(self):
        lines = api(self.base, "GET", "/logs").get("lines", [])
        return {l for l in lines if f"[script:{self.app}]" in l and "ClaudeLimits jump" in l}


def at(px, x, y):
    return px[y * W + x]


def region(px, x0, x1, y0, y1):
    return [at(px, x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]


def dark(px, x0, x1, y0, y1):
    return all(c == 0 for c in region(px, x0, x1, y0, y1))


def lit(px, x0, x1, y0, y1):
    return all(c != 0 for c in region(px, x0, x1, y0, y1))


def sig(px):
    """Fingerprint of a page: grey labels at the left of the right part, and names/symbols."""
    return frozenset((x, y) for y in range(16) for x in range(18, W)
                     if (at(px, x, y) == LABEL and x <= 25) or at(px, x, y) == NAME)


def layout_rules(name, px, walking=False):
    bad_clawd = {hex(c) for c in region(px, 0, 15, 0, 15) if c and c not in CLAWD_OK}
    allowed = RIGHT_OK | (CLAWD_OK if walking else set())  # Clawd walks across the whole display
    bad_right = {hex(c) for c in region(px, 18, 51, 0, 15) if c and c not in allowed}
    check(f"{name}: right part only whitelist colours", not bad_right, str(bad_right))
    if walking:
        return
    check(f"{name}: x 0-15 only Clawd colours", not bad_clawd, str(bad_clawd))
    check(f"{name}: x 16-17 dark", dark(px, 16, 17, 0, 15))
    check(f"{name}: row 15 at x 0-17 dark", dark(px, 0, 17, 15, 15))


def now():
    return int(time.time())


def ms():
    return time.time_ns() // 1_000_000


def limits(windows, valid=1500):
    """windows: {kind: (pct, seconds to reset or None)}."""
    t = now()
    m = P.next_measured(t)
    out = {"v": 1, "measuredAt": m, "sentAt": max(m, t), "validUntil": max(m, t) + valid, "windows": {}}
    for kind, (pct, reset) in windows.items():
        w = {"pct": pct}
        if reset is not None:
            w["resetsAt"] = t + reset
        out["windows"][kind] = w
    return out


def sessions(entries, valid=720):
    t = now()
    return {"v": 1, "seq": ms(), "sentAt": t, "validUntil": t + valid,
            "list": [{"id": i, "state": s, "since": t - 10, **({"name": n} if n else {})} for i, s, n in entries]}


def no_jump(lim):
    """A jump marker that counts the highest window with a reset as done, so no jump happens."""
    best = max(((k, w) for k, w in lim["windows"].items() if "resetsAt" in w), key=lambda kw: kw[1]["pct"], default=None)
    if best is None:
        return None
    return {"kind": best[0], "resetsAtMin": best[1]["resetsAt"] // 60, "level": 95}


def bar_fill(px, rows=(14, 15)):
    y = rows[-1]
    return [at(px, x, y) for x in range(18, W)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clock")
    ap.add_argument("--app", default="ClaudeLimitsTest")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    base = f"http://{args.clock}/api/v1"
    c = Clock(base, args.app)

    res = api(base, "PUT", f"/apps/script/{args.app}", (ROOT / "script" / "ClaudeLimits.be").read_bytes())
    check("install script under the test name", res.get("ok") is True and res.get("error") is None, json.dumps(res))
    before = (api(base, "GET", f"/apps/{args.app}/data") or {}).get("limits")
    time.sleep(10)
    after = (api(base, "GET", f"/apps/{args.app}/data") or {}).get("limits")
    check("precondition: nothing else writes to the test app for 10 s", before == after)
    c.config(lang="Deutsch", p5h=True, p7d=True, poverview=True, sessview="icons", paging="knob", psec=6, nodata="hide")
    c.data(limits=None, last=None, sessions=None, slast=None, jump=None, wjump=None, page=0, page0=None)

    both = {"five_hour": (42.5, 8100), "seven_day": (63, int(WEEK * 0.4))}
    mixed = [("aaa111", "work", "WEB"), ("bbb222", "done", None)]

    def page(lim, ses, idx, wait=1.3, **extra):
        # away first: showing the app that is already in front does not start its time again
        c.away()
        c.data(limits=lim, sessions=ses, page=idx, jump=no_jump(lim) if lim else None, **extra)
        c.show(0)
        t0 = time.time()
        while c.current() != args.app and time.time() - t0 < 4:
            time.sleep(0.2)
        time.sleep(wait)
        return c.px()

    # ---- page fingerprints and layout -------------------------------------------------------
    lim = limits(both)
    ses = sessions(mixed)
    px5 = page(lim, ses, 0)
    check("5H: grey label at x 18-24, rows 1-5", any(at(px5, x, y) == LABEL for x in range(18, 25) for y in range(1, 6)))
    check("5H: row 7 at x 18-24 dark", dark(px5, 18, 24, 7, 7))
    check("5H: bar rows 14-15 filled x 18-51", lit(px5, 18, 51, 14, 15))
    check("5H: rows 12-13 free at x 18-51", dark(px5, 18, 51, 12, 13))
    check("5H: no pace marker", PACE not in region(px5, 18, 51, 14, 15))
    layout_rules("5H", px5)
    px7 = page(lim, ses, 1)
    check("7T: pace marker at x 37 (f=0.6, +-1)", any(at(px7, x, 15) == PACE for x in (36, 37, 38)))
    layout_rules("7T", px7)
    pxo = page(lim, ses, 2)
    check("overview: rows 7 and 15 filled at x 18-51", lit(pxo, 18, 51, 7, 7) and lit(pxo, 18, 51, 15, 15))
    check("overview: rows 6, 8, 14 free at x 18-51", dark(pxo, 18, 51, 6, 6) and dark(pxo, 18, 51, 8, 8) and dark(pxo, 18, 51, 14, 14))
    check("overview: no pace marker", PACE not in region(pxo, 18, 51, 0, 15))
    layout_rules("overview", pxo)
    pxi = page(lim, ses, 3)
    syms = [x0 for x0 in range(18, 52, 7) if any(at(pxi, x, y) for x in range(x0, min(x0 + 5, 52)) for y in range(5, 10))]
    check("sessions icons: one symbol per session", len(syms) == 2, str(syms))
    check("sessions icons: works = grey dots, done = white star",
          at(pxi, 18, 7) == NAME and at(pxi, 27, 5) == WHITE, f"{hex(at(pxi, 18, 7))} {hex(at(pxi, 27, 5))}")
    layout_rules("sessions", pxi)
    signatures = {"5h": sig(px5), "7d": sig(px7), "ov": sig(pxo), "icons": sig(pxi)}
    check("the four pages have different fingerprints", len(set(signatures.values())) == 4)

    # working dots above Clawd: three samples, and the counter check without work
    dots = []
    page(lim, ses, 0)  # 5H: no session symbols there, so the dot above Clawd shows the work
    while len(dots) < 3:
        if c.current() == args.app:
            q = c.px()
            if c.current() == args.app:  # count a sample only while the app was in front before and after it
                dots.append(any(at(q, x, 1) == NAME for x in range(5, 12)))
        time.sleep(0.3)
    check("works: running dots above Clawd in every sample", all(dots), str(dots))
    check("sessions page: no dot above Clawd (the symbols show the state)", not any(at(pxi, x, 1) == NAME for x in range(5, 12)))
    pxn = page(lim, sessions([("bbb222", "done", None)]), 0)
    check("no session works: no dots above Clawd", not any(at(pxn, x, 1) == NAME for x in range(5, 12)))

    # ---- bar ----------------------------------------------------------------------------------
    def bar_at(pct, reset=int(WEEK * 0.4), kind="five_hour"):
        lm = limits({kind: (pct, reset)})
        return page(lm, None, 0)

    p = bar_at(74.9)
    row = bar_fill(p)
    w = sum(1 for col in row if col in STAGE | {WHITE})
    check("bar 74.9 %: 25 px filled, white end, grey track", w == 25 and row[24] == WHITE and row[25] == TRACK, f"w={w}")
    p = bar_at(75)
    row = bar_fill(p)
    check("bar 75 %: track tinted", row[-1] == TINT, hex(row[-1]))
    p = bar_at(95)
    row = bar_fill(p)
    check("bar 95 %: the same tint", row[-1] == TINT, hex(row[-1]))
    p = bar_at(1)
    row = bar_fill(p)
    check("bar 1 %: 1 px", row[0] == WHITE and row[1] == TRACK, f"{hex(row[0])} {hex(row[1])}")
    p = bar_at(105)
    row = bar_fill(p)
    check("bar 105 %: capped at x 51 with a white end", row[-1] == WHITE and all(col in STAGE | {WHITE} for col in row))
    p = bar_at(58, kind="seven_day")
    check("pace marker wins over the end at p=58, f=0.6", at(p, 37, 15) == PACE, hex(at(p, 37, 15)))
    p = bar_at(40, reset=None, kind="seven_day")
    check("no reset time: no pace marker", PACE not in region(p, 18, 51, 14, 15))
    layout_rules("bar without reset", p)

    # ---- time left ----------------------------------------------------------------------------
    p = bar_at(40, reset=6 * 86400 + 23 * 3600 + 1800, kind="seven_day")
    gap = next((x for x in range(25, 52) if any(at(p, x, y) == LABEL for y in range(1, 6))), 52) - 25
    check("time left 6T23H: at least 2 px to the label (or 6T)", gap >= 2, f"gap={gap}")
    c.config(lang="English")
    pe = bar_at(40, reset=2 * 86400 + 5 * 3600 + 600, kind="seven_day")
    check("English: other labels than German", sig(pe) != sig(p))
    layout_rules("English 7d", pe)
    c.config(lang="Deutsch")

    # ---- stages: orange Clawd everywhere, no error ----------------------------------------------
    for pct in (24.9, 25, 49.9, 50, 74.9, 75, 94.9, 95, 99.9, 100, 105):
        p = bar_at(pct)
        orange = sum(1 for col in region(p, 0, 15, 0, 15) if col == 0xFF7A3C)
        check(f"stage {pct}: orange Clawd, no error", orange >= 60 and c.entry().get("error") is None, f"orange={orange}")

    # ---- automatic paging -----------------------------------------------------------------------
    c.config(paging="auto", psec=6)
    lim = limits(both)
    c.data(limits=lim, sessions=sessions(mixed), jump=no_jump(lim), page0=0)
    c.away()
    c.show(0)
    t0 = time.time()
    while c.current() != args.app and time.time() - t0 < 5:
        time.sleep(0.2)
    appeared = time.time()
    seq = []
    while time.time() - appeared < 40:
        if c.current() != args.app:
            break
        k = next((k for k, s in signatures.items() if s == sig(c.px())), "?")
        if k == "?":  # a sample can catch a frame half drawn at the page change: look once more
            time.sleep(0.1)
            k = next((k for k, s in signatures.items() if s == sig(c.px())), "?")
        seq.append(k)
        time.sleep(1 - (time.time() - appeared) % 1)
    shown = time.time() - appeared
    while seq and seq[-1] == "?":  # the last sample can fall into the fade to the next app
        seq.pop()
    runs = []
    for k in seq:
        if runs and runs[-1][0] == k:
            runs[-1][1] += 1
        else:
            runs.append([k, 1])
    inner = runs[1:-1]
    order = ["5h", "7d", "ov", "icons"]
    ok_order = all(a[0] in order and b[0] in order and order[(order.index(a[0]) + 1) % 4] == b[0] for a, b in zip(runs, runs[1:]))
    check("auto: pages in the fixed order", ok_order and len(runs) >= 4, str(runs))
    check("auto: each page 6 +- 1 s", all(5 <= n <= 7 for _, n in inner) and len(inner) >= 2, str(runs))
    check("auto: app stays for 4 pages x 6 s (+- 2 s)", 22 <= shown <= 26.5, f"{shown:.1f} s")
    # restarts by PATCH every 4 s must not reset the page order
    seen = set()
    c.show(0.3)
    t0 = time.time()
    while time.time() - t0 < 24:
        api(base, "PATCH", f"/apps/{args.app}/data", {"limits": lim})
        time.sleep(1.2)
        seen.add(next((k for k, s in signatures.items() if s == sig(c.px())), "?"))
        time.sleep(max(0, 4 - (time.time() - t0) % 4))
        c.show(0)
    seen.discard("?")
    check("auto with a PATCH every 4 s: at least 3 different pages in 24 s", len(seen) >= 3, str(seen))

    # ---- knob ---------------------------------------------------------------------------------
    c.config(paging="knob")
    p0 = page(lim, sessions(mixed), 1)
    s0 = sig(p0)
    time.sleep(12)
    check("knob: no page change in 12 s", sig(c.px()) == s0)

    # ---- sessions views -------------------------------------------------------------------------
    five = [(f"s{i}aaaa", "work" if i % 2 else "done", None) for i in range(5)]
    c.config(sessview="each")
    lim1 = limits({"seven_day": (30, 100000)})
    sigs = set()
    for i in range(1, 6):
        sigs.add(sig(page(lim1, sessions(five), i)))
    check("sessions each: 5 own pages", len(sigs) == 5)
    c.config(sessview="off")
    pxo = page(lim1, sessions(five), 1)
    check("sessions off: no session page (page 2 wraps to page 1)", sig(pxo) == sig(page(lim1, sessions(five), 0)))
    check("sessions off: dots stay", any(at(pxo, x, 1) == NAME for x in range(5, 12)))
    c.config(sessview="icons")

    # ---- waits for you ----------------------------------------------------------------------------
    c.config(paging="auto")
    waiting = [("ccc333", "wait", "GARDEN"), ("aaa111", "work", None)]
    c.data(wjump=None)
    c.away()
    j0 = c.jumps()
    c.data(limits=lim1, sessions=sessions(waiting), jump=no_jump(lim1))
    t0 = time.time()
    while c.current() != args.app and time.time() - t0 < 5:
        time.sleep(0.3)
    took = time.time() - t0
    time.sleep(1.0)
    new = c.jumps() - j0
    check("wait (a): jumps to the front within 3 s and logs 'jump wait'", took <= 3 and any("jump wait" in l for l in new), f"{took:.1f} s, {new}")
    shots = []
    for _ in range(3):
        shots.append(c.px())
        time.sleep(0.3)
    check("wait: Clawd's white '!' at x 14 in one of three samples", any(any(at(q, 14, y) == WHITE for y in range(0, 5)) for q in shots))
    check("wait: the name starts at x 18, no symbol before it", all(any(at(q, x, y) == NAME for x in (18, 19, 20) for y in range(5, 10)) for q in shots))
    # the jump came during the PATCH, up to 1 s before t0: 4 s after t0 is well inside its 6 s
    time.sleep(max(0, 4.0 - (time.time() - t0)))
    q = c.px()
    check("wait: after the jump the page stays for its full time (still there after 4 s)", any(at(q, x, y) == NAME for x in (18, 19, 20) for y in range(5, 10)) and dark(q, 18, 51, 14, 15))
    c.away()
    j1 = c.jumps()
    same = json.loads(json.dumps(api(base, "GET", f"/apps/{args.app}/data")["slast"]))
    same["seq"] = ms()
    c.data(sessions=same)
    time.sleep(3)
    check("wait (b): the same wait after a restart does not jump again", c.current() != args.app and c.jumps() == j1)
    found = []
    for _ in range(2):
        c.away()
        c.show(0.5)
        t0, hit = time.time(), False
        while time.time() - t0 < 18.5 and not hit:
            q = c.px()
            hit = c.current() == args.app and any(at(q, x, 5) == NAME for x in range(31, 52)) and dark(q, 18, 51, 14, 15)
            time.sleep(0.8)
        found.append(hit)
    check("wait (c): the page comes each time the app appears", all(found), str(found))
    page(lim1, sessions([("ccc333", "done", "GARDEN")]), 0)
    tri = False
    t0 = time.time()
    while time.time() - t0 < 13:  # a whole round: 7T and the sessions page, 6 s each
        q = c.px()
        tri = tri or (c.current() == args.app and any(at(q, 14, y) == WHITE for y in range(0, 5)))
        time.sleep(0.4)
    check("wait (d): done shows no wait page (no '!' at Clawd in a whole round)", not tri)
    c.away()
    c.data(sessions=sessions(waiting, valid=-10))
    p_exp = page(lim1, sessions(waiting, valid=-10), 0)
    check("wait (e): expired sessions: no page, no dots", not any(at(p_exp, x, 1) == NAME for x in range(5, 12))
          and not any(at(p_exp, x, 5) == NAME for x in range(31, 52)))
    c.away()
    j2 = c.jumps()
    c.data(sessions=sessions([("ddd444", "wait", None)]))
    time.sleep(3)
    check("wait (f): another session waiting jumps again", any("jump wait" in l for l in c.jumps() - j2))

    # ---- jumps 75 / 95 ----------------------------------------------------------------------------
    c.away()
    reset_at = now() + 5 * 86400 + 123  # one fixed window: the same reset time in every payload
    c.data(jump=None, sessions=None, slast=None)
    j3 = c.jumps()
    for pct in (70, 80, 81, 70, 80, 96, 97):
        c.away()
        lm = limits({"seven_day": (pct, 0)})
        lm["windows"]["seven_day"]["resetsAt"] = reset_at
        c.data(limits=lm)
        time.sleep(1.5)
    new = sorted(l.rsplit(" ", 1)[-1] for l in c.jumps() - j3)
    check("jumps: exactly 75 and 95 once each", new == ["75", "95"], str(new))

    # ---- without data -----------------------------------------------------------------------------
    c.config(nodata="hide")
    c.data(limits=limits({"seven_day": (40, 100000)}, valid=2), sessions=None, slast=None)
    time.sleep(4)
    c.away()
    t0, front = time.time(), False
    while c.entry().get("skipped") is not True and time.time() - t0 < 150:
        front = front or c.current() == args.app
        time.sleep(2)
    check("nodata=hide: skipped after one round, never in front", c.entry().get("skipped") is True and not front,
          f"skipped={c.entry().get('skipped')} after {time.time() - t0:.0f} s, front={front}")
    c.config(nodata="status")
    c.data(limits=limits({"five_hour": (88, -60), "seven_day": (40, 100000)}, valid=2))
    time.sleep(4)
    c.show(1.5)
    samples = []
    for _ in range(10):  # one walk takes about 8 s; the banner is off screen part of the time
        samples.append(c.px())
        time.sleep(0.8)
    check("nodata=status: not skipped", c.entry().get("skipped") is not True)
    check("nodata=status: dimmed last value", any(DIM in region(q, 0, 51, 0, 15) for q in samples))
    for i, q in enumerate(samples[:3]):
        layout_rules(f"status sample {i + 1}", q, walking=True)
    c.data(limits=limits({"five_hour": (88, -60)}, valid=2), last=limits({"five_hour": (88, -60)}, valid=2))
    time.sleep(3)
    c.show(2.0)
    found_dash = False
    for _ in range(8):
        found_dash = found_dash or sum(1 for col in c.px() if col == DIM) <= 25
        time.sleep(0.6)
    check("nodata=status: expired window shows as --", found_dash)

    # ---- overview only with two windows -------------------------------------------------------------
    c.config(nodata="hide", paging="knob")
    one = limits({"seven_day": (30, 100000)})
    a = sig(page(one, None, 0))
    b = sig(page(one, None, 1))
    check("one window: no overview page (page 1 wraps to the 7T page)", a == b)
    check("no error at the end", c.entry().get("error") is None)

    if not args.keep:
        api(base, "DELETE", f"/apps/{args.app}")
        check("test app deleted", all(x["name"] != args.app for x in api(base, "GET", "/apps")))
    print(f"\n{len(FAILS)} failed" if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
