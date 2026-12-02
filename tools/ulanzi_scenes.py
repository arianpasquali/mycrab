#!/usr/bin/env python3
"""Full-screen scenes of Clawd for the 52x16 display. Self-check: python3 tools/ulanzi_scenes.py

scene(state, n, title, minutes) -> 832 colors; n counts steps of 0.2 s since the scene began.
The title is upper-case ASCII.
"""
import clawd

W, H = 52, 16
ORANGE, YELLOW, BRICK, BRICK2, STEEL, CREAM = 0xFF7A3C, 0xFFD030, 0xB04830, 0x8A3826, 0xA0B0C0, 0xF0E0C0
SKY, GREEN, GROUND = 0x40C8FF, 0x40E040, 0x2A3A20
PALETTE = dict(clawd.PALETTE)
TICK_S, STEP_PX, HOLD, LEFT, ROOM = 0.2, 3, 8, 18, 34  # HOLD: steps a line rests before and after it scrolls
KNOCK = 20  # steps of knocking before the title

# 3x5 font, 15 bits per character, row by row. Drawn into the bitmap because the clock's
# own 5-pixel font was not confirmed to show on this firmware.
FONT = {c: g.replace("/", "") for c, g in (p.split("=") for p in (
    "0=###/#.#/#.#/#.#/### 1=.#./##./.#./.#./### 2=###/..#/###/#../### 3=###/..#/.##/..#/### "
    "4=#.#/#.#/###/..#/..# 5=###/#../###/..#/### 6=###/#../###/#.#/### 7=###/..#/..#/.#./.#. "
    "8=###/#.#/###/#.#/### 9=###/#.#/###/..#/### A=.#./#.#/###/#.#/#.# B=##./#.#/##./#.#/##. "
    "C=.##/#../#../#../.## D=##./#.#/#.#/#.#/##. E=###/#../##./#../### F=###/#../##./#../#.. "
    "G=.##/#../#.#/#.#/.## H=#.#/#.#/###/#.#/#.# I=###/.#./.#./.#./### J=..#/..#/..#/#.#/.#. "
    "K=#.#/#.#/##./#.#/#.# L=#../#../#../#../### M=#.#/###/###/#.#/#.# N=##./#.#/#.#/#.#/#.# "
    "O=.#./#.#/#.#/#.#/.#. P=##./#.#/##./#../#.. Q=.#./#.#/#.#/##./.## R=##./#.#/##./#.#/#.# "
    "S=.##/#../.#./..#/##. T=###/.#./.#./.#./.#. U=#.#/#.#/#.#/#.#/### V=#.#/#.#/#.#/#.#/.#. "
    "W=#.#/#.#/###/###/#.# X=#.#/#.#/.#./#.#/#.# Y=#.#/#.#/.#./.#./.#. Z=###/..#/.#./#../### "
    "%=#.#/..#/.#./#../#.# -=.../.../###/.../... _=.../.../.../.../### .=.../.../.../.../.#. "
    "!=.#./.#./.#./.../.#. ?=##./..#/.#./.../.#. :=.../.#./.../.#./... ,=.../.../.../.#./#.. "
    "'=.#./.#./.../.../... /=..#/..#/.#./#../#.. (=.#./#../#../#../.#. )=.#./..#/..#/..#/.#. "
    "+=.../.#./###/.#./... &=.#./#.#/.#./#.#/.## #=#.#/###/#.#/###/#.#").split(" "))}


class Stage:
    def __init__(self):
        self.px = [0] * (W * H)

    def dot(self, x, y, c):
        if 0 <= x < W and 0 <= y < H:
            self.px[y * W + x] = c

    def box(self, x, y, w, h, c):
        for j in range(h):
            for i in range(w):
                self.dot(x + i, y + j, c)

    def crab(self, x, y, eyes="open", step=False):
        for j, row in enumerate(clawd.clawd(eyes=eyes, step=step)):
            for i, ch in enumerate(row):
                if ch in PALETTE:
                    self.dot(x + i, y + j, PALETTE[ch])

    def glyph(self, x, y, rows, c, k=1):
        for j, row in enumerate(rows):
            for i, ch in enumerate(row):
                if ch not in ". ":
                    self.box(x + i * k, y + j * k, k, k, c)

    def text(self, line, y, c, n=0):
        extra = max(0, 4 * len(line) - 1 - ROOM)
        off = min(extra, max(0, n - HOLD) * STEP_PX)
        for i, ch in enumerate(line):
            for k, bit in enumerate(FONT.get(ch, "." * 15)):
                x = 4 * i + k % 3 - off
                if bit == "#" and 0 <= x < ROOM:
                    self.dot(LEFT + x, y + k // 3, c)

    def dim(self, f):
        self.px = [sum(int((p >> s & 255) * f) << s for s in (16, 8, 0)) for p in self.px]


def brick(s, i, x=21):
    col, row = i % 6, i // 6
    s.box(x + col * 5 + (row % 2) * 2 - (row % 2), 13 - 3 * row, 4, 2, BRICK if (col + row) % 2 else BRICK2)


def house(s, x, lit):
    s.box(x, 9, 15, 7, BRICK)
    for j in range(5):
        s.box(x + 5 - j, 4 + j, 5 + 2 * j, 1, BRICK2)
    s.box(x + 11, 3, 2, 6, BRICK2)
    s.box(x + 2, 11, 3, 3, YELLOW if lit else 0x302818)
    s.box(x + 9, 11, 3, 5, 0x503018)


def mini(s, x, state, n):
    up = {"work": n // 2 % 2, "wait": (0, 1, 2, 1)[n // 2 % 4]}.get(state, 0)
    y = 9 - up
    s.box(x + 1, y, 6, 5, ORANGE)
    s.box(x, y + 2, 8, 1, ORANGE)
    for i in (1, 3, 4, 6):
        s.dot(x + i, y + 5, ORANGE)
    for i in (2, 5):
        s.box(x + i - (state == "idle"), y + 1, 1 + (state == "idle"), 1, 0)
    if state == "fail":
        s.box(x + 2, y - 4, 4, 2, 0x707880)
    if state == "wait":
        s.glyph(x + 3, 0, ["XX", "XX", "XX", "..", "XX"], YELLOW)
    if state == "ask":
        s.glyph(x + 2, 1, clawd.QUESTION, YELLOW)
    if state == "work":
        s.box(x + 7, y - 2 + 2 * (n // 2 % 2), 2, 2, STEEL)
    if state == "done":
        s.dot(x + 3, y - 3, GREEN), s.dot(x + 4, y - 2, GREEN), s.dot(x + 5, y - 3, GREEN), s.dot(x + 6, y - 4, GREEN)


def read_steps(title):
    """Steps it takes to show a title once, scrolling included."""
    extra = max(0, 4 * len(title) - 1 - ROOM)
    return 2 * HOLD + -(-extra // STEP_PX)


def length(state, title):
    """Steps a page lasts: at least 6 seconds, longer for a long title."""
    read = read_steps(title)
    return max(30, KNOCK + read if state in ("wait", "ask") else read if state == "work" else 0)


def scene(state, n, title="", minutes=0, states=()):
    s = Stage()
    if state in ("wait", "ask") and title:
        n %= KNOCK + read_steps(title)
        if n >= KNOCK:
            s.crab(1, 2, "wide")
            s.text(title, 0, 0xFFFFFF, n - KNOCK)
            s.text({"wait": "WAIT!", "ask": "ASK?"}[state], 8, YELLOW)
            return s.px
    if state == "work":
        hit = n % 6 in (3, 4)
        s.crab(0, 2, "open" if n % 30 else "blink")
        if hit:
            s.dot(14, 10, CREAM), s.dot(15, 10, CREAM), s.box(16, 9, 2, 4, STEEL)
            if n % 6 == 3:
                for x, y in ((19, 8), (20, 10), (19, 12)):
                    s.dot(x, y, YELLOW)
        else:
            s.dot(14, 9, CREAM), s.dot(15, 8, CREAM), s.box(14, 5, 4, 2, STEEL)
        for i in range(min(18, minutes + 1)):
            brick(s, i)
        s.text(title, 0, 0xFFFFFF, n)
    elif state == "wait":
        # close to the glass, knocking
        s.box(5, 2, 22, 14, ORANGE)
        for x in (9, 18):
            s.box(x, 4, 5, 6, 0x180A04)
            s.box(x + (n // 10 % 2) * 2, 5, 3, 3, CREAM)
        s.box(0, 9, 5, 4, ORANGE)
        k = n % 15
        tap = k in (3, 4, 7, 8)
        s.box(27, 9, 5, 3, ORANGE)
        s.box(30 + tap, 7 - tap, 4 + 2 * tap, 4 + 2 * tap, ORANGE)
        if k in (4, 5, 8, 9):
            for x, y in ((38, 4), (39, 6), (39, 8), (39, 10), (38, 12)):
                s.dot(x, y, 0xA08020)
        s.box(44, 1, 4, 9, YELLOW)
        s.box(44, 12, 4, 3, YELLOW)
    elif state == "ask":
        s.crab(1 + (n // 8 % 2), 2, "wide")
        s.box(24, 11, 2, 5, 0x906040)
        s.box(16, 0, 18, 12, CREAM)
        s.glyph(22, 1, ["XX.", "..X", ".X.", "...", ".X."], 0x904010, 2)
        for i in range(3):
            if n // 3 % 4 > i:
                s.box(38 + 4 * i, 13, 2, 2, YELLOW)
    elif state == "done":
        house(s, 28, True)
        jump = (0, 1, 2, 2, 1, 0)[n % 6] if n < 18 else 0
        s.crab(4, 2 - jump, "caret")
        if n < 24:
            for i, c in enumerate((YELLOW, GREEN, SKY, ORANGE, CREAM, YELLOW, GREEN, SKY)):
                s.dot(2 + i * 6 + (n // 2 + i) % 2, (n + i * 5) % 24 - 6, c)
        else:
            s.dot(39 + n // 8 % 2, 1 - n // 8 % 2, 0x707070)
    elif state == "idle":
        house(s, 32, True)
        s.crab(12, 2, "blink" if n % 25 == 0 else "caret")
    elif state == "fail":
        s.crab(4, 2, "cross")
        s.box(3, 1, 10, 3, 0x707880), s.box(5, 0, 5, 1, 0x707880)
        for i in range(3):
            s.dot(1 + 7 * i, 4 + (n // 3 + 4 * i) % 11, SKY)
        for x, y in ((22, 14), (27, 13), (33, 14), (40, 14), (29, 11), (46, 13)):
            s.box(x, y, 4, 2, BRICK2 if x % 2 else BRICK)
    elif state == "none":
        house(s, 34, False)
        s.crab(8, 3, "closed")
        z = n // 8 % 4
        if z < 3:
            s.glyph(22 + z, 7 - 2 * z, clawd.Z_BIG if z == 0 else clawd.Z_SMALL, 0xC8C8FF)
        for x, y in ((2, 2), (18, 1), (31, 3)):
            s.dot(x, y, 0x9090B0)
        s.box(26, 0, 4, 4, CREAM), s.box(25, 0, 3, 3, 0)
        s.dim(0.55)
    elif state == "all":
        for i, st in enumerate(states[:5]):
            mini(s, 1 + i * 10, st, n + i)
    return s.px


if __name__ == "__main__":
    for st in ("work", "wait", "ask", "done", "idle", "fail", "none", "all"):
        prev = None
        for n in range(80):
            px = scene(st, n, "", 30, states=("work", "wait", "ask", "done", "idle", "fail"))
            assert len(px) == W * H and all(0 <= p <= 0xFFFFFF for p in px)
            # never flash: total light may change by at most 5 % of full light per step
            lum = sum((p >> 16) + (p >> 8 & 255) + (p & 255) for p in px) / (765 * W * H)
            assert prev is None or abs(lum - prev) < 0.05, (st, n, lum, prev)
            prev = lum
    # a title scrolls to its last letter before its page ends, and never runs into Clawd
    t = "FIX THE LOGIN PAGE"
    a, b = scene("work", length("work", t) - 2, t), scene("work", length("work", t) - 8, t)
    assert [p[:5 * W] for p in (a, b)][0] == b[:5 * W] and not any(a[y * W + x] for y in range(5) for x in range(14))
    assert all(len(g) == 15 for g in FONT.values())
    print("ok")
