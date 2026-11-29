#!/usr/bin/env python3
"""Checks the ClaudeLimits script 2.1 on a real AWTRIX NG clock (writes test data to it).

  python3 tools/script-test.py <clock-address> [--app ClaudeLimitsTest] [--keep]

Installs script/ClaudeLimits.be under a test name the mod never sends to, then checks pages,
layout, colours, bar, time left, the intro, paging with a time per view, the project pages
with their running titles, the "waits for you" page, jumps and the behaviour without data, by
reading the clock's screen, app list and log. At the end it deletes the test app (unless
--keep). Exit 0 when every check passes. Takes about 12 minutes.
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


def sig(px):
    """Fingerprint of a limits page: grey labels at the left of the right part, and light grey."""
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
    return any(line1(px))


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


def shift_of(a, b, max_s=40):
    """How far line 2 moved left from sample a to sample b (best match, in px)."""
    best, best_s = None, None
    for sh in range(0, max_s + 1):
        bad = n = 0
        for y in range(8, 15):
            for x in range(18, W - sh):
                n += 1
                bad += (at(a, x + sh, y) != 0) != (at(b, x, y) != 0)
        if n and (best is None or bad / n < best):
            best, best_s = bad / n, sh
    return best_s, best


def bar_fill(px, rows=(14, 15)):
    y = rows[-1]
    return [at(px, x, y) for x in range(18, W)]


SECS = ("sec_wait", "sec_5h", "sec_7d", "sec_overview", "sec_session", "sec_status")
DATA_KEYS = ("limits", "last", "sessions", "slast", "jump", "wjump", "page", "pstart", "pshift",
             "intro0", "shown", "showdur")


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
    c.config(lang="Deutsch", p5h=True, p7d=True, poverview=True, pprojects=True, intro=False, paging="knob",
             nodata="hide", **{k: 6 for k in SECS})
    c.data(**{k: None for k in DATA_KEYS})

    both = {"five_hour": (42.5, 8100), "seven_day": (63, int(WEEK * 0.4))}
    mixed = [("aaa111", "work", "web-shop", "Fix the checkout"), ("bbb222", "done", "web-shop", "Update the README")]

    def appear(wait):
        c.show(0)
        t0 = time.time()
        while c.current() != args.app and time.time() - t0 < 4:
            time.sleep(0.2)
        time.sleep(wait)

    def page(lim, ses, idx, wait=1.3, **extra):
        # away first: showing the app that is already in front does not start its time again
        c.away()
        c.data(limits=lim, sessions=ses, page=idx, jump=no_jump(lim) if lim else None, **extra)
        appear(wait)
        return c.px()

    def samples(seconds, step=0.3):
        """Screens of the app; a sample counts only while the app was in front before and after it."""
        out = []
        t0 = time.time()
        while time.time() - t0 < seconds:
            if c.current() == args.app:
                q = c.px()
                if c.current() == args.app:
                    out.append(q)
            time.sleep(step)
        return out

    # ---- limits pages and the project page --------------------------------------------------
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
    signatures = {"5h": sig(px5), "7d": sig(px7), "ov": sig(pxo)}
    check("the three limits pages have different fingerprints", len(set(signatures.values())) == 3)

    def kind(px):
        if is_intro(px):
            return "intro"
        if is_project(px):
            return "proj"
        return next((k for k, s in signatures.items() if s == sig(px)), "?")

    pp = page(lim, ses, 3, wait=0.5)
    check("project page: project name in white in rows 1-5 from x 18", is_project(pp)
          and any(at(pp, x, y) == WHITE for x in (18, 19) for y in range(1, 6)))
    check("project page: titles in light grey in rows 9-13", any(at(pp, x, y) == NAME for x in range(18, W) for y in range(9, 14)))
    check("project page: rows 14-15 free at x 18-51 except descenders", dark(pp, 18, 51, 15, 15))
    layout_rules("project", pp)
    run = samples(13)
    check("project page: no page change in knob mode", sum(kind(q) == "proj" for q in run) >= len(run) - 1 and len(run) >= 15,
          f"{len(run)} samples: {[kind(q) for q in run if kind(q) != 'proj']}")
    check("project page: the titles move (samples differ)", len({line2(q) for q in run}) >= 5)
    check("project page: Clawd shows both sessions (work dots and done star)",
          any(dots(q) for q in run) and any(star(q) and not dots(q) for q in run))
    check("project page: x 16-17 dark in every sample", all(dark(q, 16, 17, 0, 15) for q in run))

    # working dots above Clawd on the limits pages, none without work
    dts = []
    page(lim, ses, 0)
    while len(dts) < 3:
        if c.current() == args.app:
            q = c.px()
            if c.current() == args.app:  # count a sample only while the app was in front before and after it
                dts.append(dots(q, range(5, 12)))
        time.sleep(0.3)
    check("works: running dots above Clawd in every sample", all(dts), str(dts))
    pxn = page(lim, sessions([("bbb222", "done", "web-shop", None)]), 0)
    check("no session works: no dots above Clawd", not dots(pxn, range(5, 12)))

    # ---- line 1: long names run once and stand, short names stand ---------------------------
    lim1 = limits({"seven_day": (30, 100000)})
    longp = [("eee555", "done", "awtrix-claude-limits-project", "Title")]
    page(lim1, sessions(longp), 1, wait=0.0)
    t0 = time.time()
    first = []
    while time.time() - t0 < 2.0:
        first.append(line1(c.px()))
        time.sleep(0.2)
    time.sleep(max(0, 6.5 - (time.time() - t0)))
    a1 = line1(c.px())
    time.sleep(1.5)
    a2 = line1(c.px())
    check("long project name: runs at first", len(set(first)) >= 3)
    check("long project name: stands still after the run", a1 == a2)
    shortp = [("fff666", "done", "garden", "Water")]
    page(lim1, sessions(shortp), 1, wait=0.0)
    time.sleep(0.6)
    sh = [line1(c.px()) for _ in range(4) if time.sleep(0.5) is None]
    check("short project name: stands from the start", len(set(sh)) == 1 and any(sh[0]))
    check("short title of one session: stands", len({line2(c.px()) for _ in range(3) if time.sleep(0.4) is None}) == 1)

    # ---- every printable ASCII character, no error --------------------------------------------
    chars = "".join(chr(i) for i in range(32, 127))
    asc = [("ggg777", "done", "ascii", chars[:48]), ("hhh888", "work", "ascii", chars[48:])]
    q = page(lim1, sessions(asc), 1)
    check("all printable ASCII in titles: drawn without error", is_project(q) and c.entry().get("error") is None)

    # ---- the position of the titles survives a restart by PATCH --------------------------------
    # the titles run at 16 px/s
    two = [("iii999", "work", "slow", "A rather long first title"), ("jjj000", "done", "slow", "And a second one")]
    page(lim1, sessions(two), 1, wait=3.0)
    a, ta = c.px(), time.time()
    time.sleep(1.0)
    b, tb = c.px(), time.time()
    v, _ = shift_of(a, b)
    api(base, "PATCH", f"/apps/{args.app}/data", {"limits": lim1})
    time.sleep(1.0)
    d, td = c.px(), time.time()
    s2, err = shift_of(b, d)
    expect = 16 * (td - tb)
    check("restart by PATCH: the titles go on at the same place (+-4 px)",
          v is not None and abs(s2 - expect) <= 4 and err < 0.15, f"moved {s2} px in {td - tb:.1f} s, expected {expect:.0f}, without PATCH {v} px/s")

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

    # ---- intro ----------------------------------------------------------------------------------
    c.config(intro=True)
    c.away()
    c.data(limits=lim, sessions=sessions(mixed), jump=no_jump(lim), page=0)
    c.show(0)
    t_show = time.time()
    shots = []
    while time.time() - t_show < 2.2:
        shots.append((time.time() - t_show, c.px()))
        time.sleep(0.25)
    # the fade from the other app takes 0.3 to 0.9 s; from the first intro frame to 1.9 s only Clawd
    t_in = next((t for t, q in shots if is_intro(q)), 9)
    walk = [(t, orange_x(q)) for t, q in shots if t_in <= t <= 1.5]
    check("intro: only Clawd on the display after the fade until 1.5 s", t_in <= 1.0 and len(walk) >= 3 and all(is_intro(q) for t, q in shots if t_in <= t <= 1.5),
          str([(round(t, 1), kind(q)) for t, q in shots]))
    check("intro: Clawd walks to the left", len(walk) >= 2 and walk[0][1] > walk[-1][1] + 8, str([(round(t, 1), x) for t, x in walk]))
    time.sleep(max(0, 3.4 - (time.time() - t_show)))
    check("intro: then the first page (5H)", kind(c.px()) == "5h")
    # a PATCH during the intro does not start it again
    c.away()
    c.show(0)
    t_show = time.time()
    time.sleep(1.0)
    api(base, "PATCH", f"/apps/{args.app}/data", {"limits": lim})
    time.sleep(max(0, 3.3 - (time.time() - t_show)))
    k1 = kind(c.px())
    check("intro: a PATCH during the intro does not start it again", k1 == "5h", k1)
    c.config(intro=False)
    check("intro off: the first page at once", kind(page(lim, ses, 0, wait=0.9)) == "5h")

    # ---- automatic paging: a time per view, with the intro --------------------------------------
    c.config(paging="auto", intro=True, sec_5h=4, sec_7d=5, sec_overview=6, sec_session=4)
    lim = limits(both)
    shorts = [("aaa111", "work", "web-shop", "One"), ("bbb222", "done", "web-shop", "Two")]  # one run: under 8 s
    c.data(limits=lim, sessions=sessions(shorts), jump=no_jump(lim))
    c.away()
    c.show(0)
    t0 = time.time()
    while c.current() != args.app and time.time() - t0 < 5:
        time.sleep(0.2)
    appeared = time.time()
    seq = []
    while time.time() - appeared < 45:
        if c.current() != args.app:
            break
        k = kind(c.px())
        if k == "?":  # a sample can catch a frame half drawn at the page change: look once more
            time.sleep(0.1)
            k = kind(c.px())
        seq.append((time.time() - appeared, k))
        time.sleep(0.5 - (time.time() - appeared) % 0.5)
    shown = time.time() - appeared
    while seq and seq[-1][1] == "?":  # the last sample can fall into the fade to the next app
        seq.pop()
    # a view lasts from its first sample to the first sample of the next view (a stalled
    # screen request then only blurs the edge instead of dropping samples)
    runs = []
    for ts, k in seq:
        if k != "?" and (not runs or runs[-1][0] != k):
            runs.append([k, ts])
    ends = [r[1] for r in runs[1:]] + [shown]
    secs = [[k, round(e - s, 1)] for (k, s), e in zip(runs, ends)]
    check("auto: intro, 5H, 7T, overview, project page, in this order, nothing else",
          [k for k, _ in secs] == ["intro", "5h", "7d", "ov", "proj"], str(secs))
    want = {"intro": 2.5, "5h": 4, "7d": 5, "ov": 6, "proj": 8}
    check("auto: every view its own time (+-1 s; project page = 2 sessions x 4 s, +-2 s)",
          all(abs(n - want.get(k, 0)) <= (2 if k == "proj" else 1) for k, n in secs[:-1]) and abs(secs[-1][1] - want.get(secs[-1][0], 0)) <= 2, str(secs))
    check("auto: app stays for intro + 4 + 5 + 6 + 8 s (25.5 +- 2 s)", 23.5 <= shown <= 27.5, f"{shown:.1f} s")
    c.config(intro=False, **{k: 6 for k in SECS})

    # long titles: the project page stays until they have run through once at 16 px/s
    c.config(paging="knob")
    q = page(limits({"seven_day": (30, 100000)}), sessions([("lll111", "done", "zeros", "0" * 8)]), 1)
    xs = [x for x in range(18, W) for y in range(9, 14) if at(q, x, y) == NAME]
    w8 = max(xs) - min(xs) + 1 if xs else 0
    w60 = (w8 + 1) * 60 // 8 - 1  # zeros all have the same width
    dash = 3  # "-" in the small font, 3 px (+- 1 px changes the run by 0.06 s)
    run = (w60 + 3 + dash + 3) / 16
    c.config(paging="auto", sec_7d=4, sec_session=4)
    lz = limits({"seven_day": (30, 100000)})
    c.data(limits=lz, sessions=sessions([("lll111", "done", "zeros", "0" * 60)]), jump=no_jump(lz))
    c.away()
    c.show(0)
    t0 = time.time()
    while c.current() != args.app and time.time() - t0 < 5:
        time.sleep(0.2)
    appeared = time.time()
    seq = []
    while time.time() - appeared < 30 and c.current() == args.app:
        seq.append(kind(c.px()))
        time.sleep(0.5 - (time.time() - appeared) % 0.5)
    pj = seq.count("proj") / 2
    # the clock leaves the app 1 to 2 s after duration(): the last page stays that much longer
    check(f"long title: the project page stays one run ({run:.1f} s, up to 2.5 s more) instead of 4 s", w8 > 0 and run - 1 <= pj <= run + 2.5,
          f"8 zeros {w8} px, project page {pj:.1f} s, {seq}")
    # a long project name: the page stays until line 1 has run through once (0.5 s, run, 1 s hold)
    c.config(sec_session=3)
    name_run = 0.5 + ((w8 + 1) * 40 // 8 - 1 - 34) / 16 + 1.0
    lz = limits({"seven_day": (30, 100000)})
    c.data(limits=lz, sessions=sessions([("mmm111", "done", "0" * 40, "Short")]), jump=no_jump(lz))
    c.away()
    c.show(0)
    t0 = time.time()
    while c.current() != args.app and time.time() - t0 < 5:
        time.sleep(0.2)
    appeared = time.time()
    seq = []
    while time.time() - appeared < 25 and c.current() == args.app:
        seq.append(kind(c.px()))
        time.sleep(0.5 - (time.time() - appeared) % 0.5)
    pj = seq.count("proj") / 2
    check(f"long project name: the page stays until it has run once ({name_run:.1f} s, up to 2.5 s more) instead of 3 s",
          name_run - 1 <= pj <= name_run + 2.5, f"project page {pj:.1f} s")
    c.config(**{k: 6 for k in SECS})
    lim = limits(both)  # newer than the limits above: the script takes it
    c.data(limits=lim, sessions=sessions(shorts), jump=no_jump(lim))
    # restarts by PATCH every 4 s must not reset the page order
    seen = set()
    c.show(0.3)
    t0 = time.time()
    while time.time() - t0 < 24:
        api(base, "PATCH", f"/apps/{args.app}/data", {"limits": lim})
        time.sleep(1.2)
        seen.add(kind(c.px()))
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

    # ---- project pages ----------------------------------------------------------------------------
    lim1 = limits({"seven_day": (30, 100000)})  # newer than every value before: the script takes it
    five = [("s1aaaa", "work", "alpha", "One"), ("s2aaaa", "done", "beta", "Two"), ("s3aaaa", "work", "alpha", "Three"),
            ("s4aaaa", "done", "gamma", "Four"), ("s5aaaa", "done", None, None)]
    names = [line1(page(lim1, sessions(five), i)) for i in range(1, 5)]
    check("project pages: one page per project (alpha twice), a session without a project gets its own",
          len(set(names)) == 4 and all(any(n) for n in names), f"{len(set(names))} different")
    check("project pages: 7T and 4 project pages, then the order wraps", not is_project(page(lim1, sessions(five), 5)))
    c.config(pprojects=False)
    q = page(lim1, sessions(five), 1)
    check("project pages off: no project page (page 2 wraps to page 1)", sig(q) == sig(page(lim1, sessions(five), 0)) and not is_project(q))
    check("project pages off: dots stay", dots(q, range(5, 12)))
    c.config(pprojects=True)

    # ---- waits for you ----------------------------------------------------------------------------
    lim1 = limits({"seven_day": (30, 100000)})
    c.config(paging="auto", intro=True)
    waiting = [("ccc333", "wait", "garden", "Approve the command"), ("aaa111", "work", "web-shop", "Fix the checkout")]
    c.data(wjump=None)
    c.away()
    j0 = c.jumps()
    api(base, "PATCH", f"/apps/{args.app}/data", {"limits": lim1, "sessions": sessions(waiting), "jump": no_jump(lim1)})
    t0 = time.time()
    while c.current() != args.app and time.time() - t0 < 5:
        time.sleep(0.2)
    took = time.time() - t0
    early = samples(max(0.3, 2.0 - (time.time() - t0)), step=0.2)
    new = c.jumps() - j0
    check("wait (a): jumps to the front within 3 s and logs 'jump wait'", took <= 3 and any("jump wait" in l for l in new), f"{took:.1f} s, {new}")
    check("wait: the intro comes first", any(is_intro(q) for q in early) and not any(is_project(q) for q in early),
          str([kind(q) for q in early]))
    time.sleep(max(0, 3.2 - (time.time() - t0)))
    shots = samples(1.2)
    check("wait: then Clawd's white '!' at x 14 in one of the samples", any(bang(q) for q in shots))
    check("wait: project in line 1, the title in line 2", all(is_project(q) for q in shots)
          and all(any(at(q, x, y) == NAME for x in range(18, W) for y in range(9, 14)) for q in shots))
    # the jump came during the PATCH, up to 1 s before t0: intro 2.5 s, then 6 s of the page
    time.sleep(max(0, 7.5 - (time.time() - t0)))
    q = c.px()
    check("wait: after the jump the page stays for its full time (still there after 7.5 s)", is_project(q) and line1(q) == line1(shots[-1]))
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
        while time.time() - t0 < 8 and not hit:
            q = c.px()
            hit = c.current() == args.app and bang(q) and is_project(q)
            time.sleep(0.25)
        found.append(hit)
    check("wait (c): the page comes each time the app appears", all(found), str(found))
    c.away()
    j2 = c.jumps()
    asking = [("kkk111", "ask", "garden", "Approve the plan")]
    c.data(sessions=sessions(asking))
    t0 = time.time()
    time.sleep(1.5)
    check("ask (a): a question jumps to the front as well", any("jump wait" in l for l in c.jumps() - j2))
    time.sleep(max(0, 3.2 - (time.time() - t0)))
    shots = samples(3.0)
    check("ask: Clawd's white '?' at x 13-15", any(qmark(q) for q in shots) and not any(bang(q) for q in shots),
          f"{len(shots)} samples, {sum(qmark(q) for q in shots)} with '?'")
    c.config(intro=False)
    page(lim1, sessions([("ccc333", "done", "garden", "Approve the command")]), 0)
    tri = False
    t0 = time.time()
    while time.time() - t0 < 13:  # a whole round: 7T and the project page, 6 s each
        q = c.px()
        tri = tri or (c.current() == args.app and (bang(q) or qmark(q)))
        time.sleep(0.4)
    check("wait (d): done shows no wait page (no '!' or '?' at Clawd in a whole round)", not tri)
    c.away()
    c.data(sessions=sessions(waiting, valid=-10))
    p_exp = page(lim1, sessions(waiting, valid=-10), 0)
    check("wait (e): expired sessions: no page, no dots", not dots(p_exp, range(5, 12)) and not is_project(p_exp))
    c.away()
    j3 = c.jumps()
    c.data(sessions=sessions([("ddd444", "wait", None, None)]))
    time.sleep(3)
    check("wait (f): another session waiting jumps again", any("jump wait" in l for l in c.jumps() - j3))

    # ---- jumps 75 / 95 ----------------------------------------------------------------------------
    c.away()
    reset_at = now() + 5 * 86400 + 123  # one fixed window: the same reset time in every payload
    c.data(jump=None, sessions=None, slast=None)
    j4 = c.jumps()
    for pct in (70, 80, 81, 70, 80, 96, 97):
        c.away()
        lm = limits({"seven_day": (pct, 0)})
        lm["windows"]["seven_day"]["resetsAt"] = reset_at
        c.data(limits=lm)
        time.sleep(1.5)
    new = sorted(l.rsplit(" ", 1)[-1] for l in c.jumps() - j4)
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
    shots = []
    for _ in range(10):  # one walk takes about 8 s; the banner is off screen part of the time
        shots.append(c.px())
        time.sleep(0.8)
    check("nodata=status: not skipped", c.entry().get("skipped") is not True)
    check("nodata=status: dimmed last value", any(DIM in region(q, 0, 51, 0, 15) for q in shots))
    for i, q in enumerate(shots[:3]):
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
