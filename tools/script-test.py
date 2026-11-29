#!/usr/bin/env python3
"""Short check of the ClaudeLimits script 2.2 on a real AWTRIX NG clock (writes test data to it).

  python3 tools/script-test.py <clock-address> [--app ClaudeLimitsTest] [--keep]

Installs script/ClaudeLimits.be under a test name the mod never sends to and checks the
settings, the bar colors per mood stage, custom colors, the label against the time left,
"Each turn" (all and one), a project page, the "waits for you" jump and the intro, by reading
the clock's screen, app list and log. At the end it deletes the test app (unless --keep).
Exit 0 when every check passes. Takes about 3 minutes.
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
LABEL, NAME, WHITE, DIGIT, LETTER = 0xA8A8A8, 0xE0E0E0, 0xFFFFFF, 0xFFFFFF, 0x808080
GREEN, YELLOW, RED = 0x40E040, 0xFFD030, 0xFF3020
CLAWD_OK = {0xFF7A3C, 0x40C8FF, 0xC8C8FF, 0xE0E0E0, 0xFFFFFF}
WEEK = 604800
SECS = ("sec_wait", "sec_5h", "sec_7d", "sec_overview", "sec_session", "sec_status")
DATA_KEYS = ("limits", "last", "sessions", "slast", "jump", "wjump", "page", "pstart", "pshift",
             "intro0", "shown", "showdur", "turn", "pick")
GROUPS = ["General", "Waiting for you", "5-hour page", "7-day page", "Overview", "Project pages", "Status page"]
COLORS = ["c5h_1", "c5h_2", "c5h_3", "c5h_4", "c5h_5", "c5h_bg", "c7d_1", "c7d_2", "c7d_3", "c7d_4", "c7d_5",
          "c7d_bg", "c7d_pace", "cov_1", "cov_2", "cov_3", "cov_4", "cov_5", "cov_bg"]
DEFAULTS = {k: v for k, v in zip(COLORS, [GREEN, GREEN, GREEN, YELLOW, RED, 0x202020] * 2)}
DEFAULTS.update({"c7d_bg": 0x202020, "c7d_pace": 0x8080FF, "cov_1": GREEN, "cov_2": GREEN, "cov_3": GREEN,
                 "cov_4": YELLOW, "cov_5": RED, "cov_bg": 0x202020})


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
        time.sleep(1.5)  # a pause of more than half a second without frames starts a new appearance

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
    """entries: (id, state, project or None, title or None)."""
    t = now()
    out = []
    for nr, (i, s, proj, title) in enumerate(entries, 1):
        e = {"id": i, "nr": nr, "state": s, "since": t - 10}
        if proj:
            e["project"] = proj
        if title:
            e["title"] = title
        out.append(e)
    return {"v": 1, "seq": ms(), "sentAt": t, "validUntil": t + valid, "list": out}


def no_jump(lim):
    """A jump marker that counts the highest window with a reset as done, so no jump happens."""
    best = max(((k, w) for k, w in lim["windows"].items() if "resetsAt" in w), key=lambda kw: kw[1]["pct"], default=None)
    if best is None:
        return None
    return {"kind": best[0], "resetsAtMin": best[1]["resetsAt"] // 60, "level": 95}


def line1(px):
    """The white project name in rows 1-5 right of Clawd."""
    return tuple(at(px, x, y) == WHITE for y in range(0, 7) for x in range(18, W))


def line2(px):
    return tuple(at(px, x, y) for y in range(8, 15) for x in range(18, W))


def is_project(px):
    """White project name on top and light grey titles below (limit pages have white digits too)."""
    return any(line1(px)) and any(at(px, x, y) == NAME for x in range(18, W) for y in range(9, 14))


def is_intro(px):
    """Only Clawd on the display: Clawd colours, at most 14 px wide."""
    xs = [i % W for i, c in enumerate(px) if c]
    return bool(xs) and all(c in CLAWD_OK for c in px if c) and max(xs) - min(xs) <= 13


def orange_x(px):
    xs = [i % W for i, c in enumerate(px) if c == 0xFF7A3C]
    return sum(xs) / len(xs) if xs else None


def dots(px, xs=(5, 8)):
    return any(at(px, x, 1) == NAME for x in xs)


def star(px):
    """The done star (big or small): its centre column at x 13, rows 1 and 3."""
    return at(px, 13, 1) == NAME and at(px, 13, 3) == NAME


def bang(px):
    return any(at(px, 14, y) == WHITE for y in range(1, 5)) and at(px, 13, 0) != WHITE


def qmark(px):
    return at(px, 13, 0) == WHITE and at(px, 14, 0) == WHITE


def digits(px, y0, y1):
    """Colors of the percent digits: right part, rows y0-y1, without the grey %."""
    return {at(px, x, y) for x in range(30, W) for y in range(y0, y1 + 1)} - {0, LETTER}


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
    time.sleep(1.5)
    fields = api(base, "GET", f"/apps/{args.app}/config")["fields"]
    order = []
    for f in fields:
        if not order or order[-1] != f.get("group"):
            order.append(f.get("group"))
    check("config: groups in order, each in one block", order == GROUPS, str(order))
    longest = max(len(f.get("help", "")) for f in fields)
    check("config: help texts at most 90 characters", longest <= 90, f"longest {longest}")
    c.config(lang="Deutsch", p5h=True, p7d=True, poverview=True, pprojects=True, intro=False, paging="knob",
             perturn="all", nodata="hide", **{k: 6 for k in SECS}, **DEFAULTS)
    c.data(**{k: None for k in DATA_KEYS})

    def page(lim, ses, idx, wait=1.3):
        # away first: showing the app that is already in front does not start a new appearance
        c.away()
        c.data(limits=lim, sessions=ses, page=idx, jump=no_jump(lim) if lim else None)
        c.show(0)
        t0 = time.time()
        while c.current() != args.app and time.time() - t0 < 4:
            time.sleep(0.2)
        time.sleep(wait)
        return c.px()

    # ---- default colors at the stage limits (5-hour page: bar fill at x 18, percent digits) ----
    bad = []
    for pct, want in ((74.9, GREEN), (75, YELLOW), (94.9, YELLOW), (95, RED), (105, RED)):
        q = page(limits({"five_hour": (pct, 8100)}), None, 0)
        got = (at(q, 18, 15), digits(q, 7, 11))
        if got != (want, {want}):
            bad.append((pct, hex(got[0]), [hex(x) for x in got[1]]))
    check("default colors: bar and percent follow the mood stages (74.9 / 75 / 94.9 / 95 / 105 %)", not bad, str(bad))

    # ---- custom colors ---------------------------------------------------------------------------
    c.config(c5h_4=0x00FFFF, c5h_bg=0x400040, c7d_2=0xFF00FF, c7d_pace=0x00FF00, cov_1=0x0000FF)
    q = page(limits({"five_hour": (80, 8100)}), None, 0)
    check("5h: own color for 75-95 % on bar and percent, own background",
          at(q, 18, 15) == 0x00FFFF and digits(q, 7, 11) == {0x00FFFF} and at(q, 51, 15) == 0x400040,
          f"{hex(at(q, 18, 15))} {[hex(x) for x in digits(q, 7, 11)]} {hex(at(q, 51, 15))}")
    q7 = page(limits({"seven_day": (30, int(WEEK * 0.4))}), None, 0)
    check("7d: own color for 25-50 % and own pace mark",
          at(q7, 18, 15) == 0xFF00FF and any(at(q7, x, 15) == 0x00FF00 for x in (36, 37, 38)),
          f"{hex(at(q7, 18, 15))} {[hex(at(q7, x, 15)) for x in (36, 37, 38)]}")
    qo = page(limits({"five_hour": (10, 8100), "seven_day": (30, 200000)}), None, 2)
    check("overview: own color for 0-25 %, 25-50 % stays default",
          at(qo, 18, 7) == 0x0000FF and at(qo, 18, 15) == GREEN, f"{hex(at(qo, 18, 7))} {hex(at(qo, 18, 15))}")
    c.config(**DEFAULTS)
    # label "7T" and time left "xTyH": digits white, letters dark grey, nothing else
    top = {at(q7, x, y) for x in range(18, W) for y in range(1, 6)} - {0}
    lab7 = {at(q7, x, y) for x in range(18, 25) for y in range(1, 6)} - {0}
    check("digits white, letters dark grey in label and time left", top == {DIGIT, LETTER} and lab7 == {DIGIT, LETTER},
          f"top {[hex(x) for x in top]}, label {[hex(x) for x in lab7]}")

    # ---- page kinds for the paging checks --------------------------------------------------------
    both = limits({"five_hour": (42.5, 8100), "seven_day": (63, int(WEEK * 0.4))})
    ref5 = page(both, None, 0)
    ref7 = page(both, None, 1)
    lab = lambda q: frozenset((x, y) for x in range(18, 25) for y in range(1, 6) if at(q, x, y))

    def kind(q):
        if is_intro(q):
            return "intro"
        if is_project(q):
            return "proj"
        if at(q, 18, 7) and at(q, 18, 15) and not at(q, 18, 14):
            return "ov"
        return {lab(ref5): "5h", lab(ref7): "7d"}.get(lab(q), "?")

    def watch(seconds, patch_at=None):
        """Kinds shown during one appearance: [(t, kind)] until the app leaves."""
        c.show(0)
        t0 = time.time()
        while c.current() != args.app and time.time() - t0 < 4:
            time.sleep(0.2)
        t0, out, patched = time.time(), [], False
        while time.time() - t0 < seconds and c.current() == args.app:
            if patch_at is not None and not patched and time.time() - t0 >= patch_at:
                api(base, "PATCH", f"/apps/{args.app}/data", {"limits": both})
                patched = True
            q = c.px()
            if c.current() != args.app:  # the screen may already show the next app
                break
            k = kind(q)
            if k != "?" and (not out or out[-1][1] != k):
                out.append((round(time.time() - t0, 1), k))
            time.sleep(0.3)
        return out

    # ---- Each turn: all ----------------------------------------------------------------------------
    ses = sessions([("aaa111", "work", "web-shop", "Fix the checkout"), ("bbb222", "done", "web-shop", "Hub images")])
    c.config(paging="auto", perturn="all", **{k: 3 for k in SECS})
    c.away()
    c.data(limits=both, sessions=ses, jump=no_jump(both))
    run = watch(40, patch_at=4.5)
    check("each turn all: 5h, 7d, overview, project page in one appearance, a PATCH in 7d does not start over",
          [k for _, k in run] == ["5h", "7d", "ov", "proj"], str(run))

    # ---- Each turn: one ----------------------------------------------------------------------------
    c.config(perturn="one")
    c.data(sessions=None, slast=None, turn=None, pick=None)
    seen = []
    for _ in range(2):
        c.away()
        seen.append([k for _, k in watch(15)])
    # a waiting session between 7d and the overview: it comes first, then the rotation goes on
    c.away()
    ws = sessions([("ccc333", "wait", "garden", "Approve the plan")])
    c.data(sessions=ws, wjump="ccc333:" + str(ws["list"][0]["since"]))  # counted as jumped: no jump
    w = [k for _, k in watch(15)]
    c.away()
    c.data(sessions=None, slast=None)
    seen.append([k for _, k in watch(15)])
    check("each turn one: three appearances show 5h, 7d and the overview, one page each",
          seen == [["5h"], ["7d"], ["ov"]], str(seen))
    check("each turn one: a waiting session comes first, then the rotation goes on (overview, not 5h)",
          w == ["proj"] and seen[2] == ["ov"], f"{w} then {seen[2]}")

    # ---- project page, jump, intro -----------------------------------------------------------------
    c.config(paging="knob", perturn="all", **{k: 6 for k in SECS})
    pq = page(both, ses, 3, wait=0.6)
    time.sleep(1.0)
    pq2 = c.px()
    check("project page: name in line 1, titles in line 2 that move",
          is_project(pq) and any(at(pq, x, y) == NAME for x in range(18, W) for y in range(9, 14)) and line2(pq) != line2(pq2))
    c.config(paging="auto", intro=True)
    c.away()
    j0 = c.jumps()
    api(base, "PATCH", f"/apps/{args.app}/data", {"limits": both, "wjump": None, "jump": no_jump(both),
        "sessions": sessions([("ddd444", "wait", "garden", "Approve the command")])})
    t0 = time.time()
    while c.current() != args.app and time.time() - t0 < 5:
        time.sleep(0.2)
    took = time.time() - t0
    early = []
    while time.time() - t0 < 2.0:
        early.append(c.px())
        time.sleep(0.2)
    time.sleep(max(0, 3.5 - (time.time() - t0)))
    later = [c.px()]
    check("waiting: jumps to the front within 3 s and logs 'jump wait'", took <= 3 and any("jump wait" in l for l in c.jumps() - j0), f"{took:.1f} s")
    later += [c.px() for _ in range(3) if time.sleep(0.3) is None]
    check("intro first (only Clawd), then the waiting page with its '!'",
          any(is_intro(q) for q in early) and all(is_project(q) for q in later) and any(bang(q) for q in later),
          f"{[kind(q) for q in early]} then {[kind(q) for q in later]}")
    check("no error at the end", c.entry().get("error") is None)

    if not args.keep:
        api(base, "DELETE", f"/apps/{args.app}")
        check("test app deleted", all(x["name"] != args.app for x in api(base, "GET", "/apps")))
    print(f"\n{len(FAILS)} failed" if FAILS else "\nall checks passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
