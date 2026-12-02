"""Clawd's silhouette, eyes, effects and moods: one source for every picture of him.

Clawd keeps one silhouette: a 10x8 body, arms sticking out left and right (fixed, never
animated, as in the original logo), four short legs.

Characters in a grid: "." off, "O" body (orange), "E" eye (off), "B" sweat drop,
"Z" sleep letter, "W" dot (white), "Y" exclamation mark, "G" check mark.
"""

from collections.abc import Sequence

type Grid = list[list[str]]
type Mood = tuple[list[Grid], int]  # frames, frame time in ms

SIZE = 16

# Colors on the clock. Every detail keeps at least one channel near 0xA0 or above,
# so it stays visible at brightness 10.
PALETTE = {
    "O": 0xFF7A3C,  # Clawd orange
    "B": 0x40C8FF,  # sweat drop
    "Z": 0xC8C8FF,  # sleep letter
    "W": 0xE0E0E0,  # thinking / typing dot
    "Y": 0xFFFFFF,  # exclamation mark (white: yellow merged with orange at brightness 10, design decision, Nov 2026)
    "G": 0x40E040,  # check mark
}

Z_BIG = ["ZZZ", "..Z", ".Z.", "Z..", "ZZZ"]
Z_SMALL = ["ZZ", ".Z", "Z.", "ZZ"]
EXCLAIM = ["Y", "Y", "Y", ".", "Y"]
QUESTION = ["YY.", "..Y", ".Y.", "...", ".Y."]
STAR_BIG = ["..W..", "..W..", "WW.WW", "..W..", "..W.."]
STAR_SMALL = [".....", "..W..", ".W.W.", "..W..", "....."]

# Clawd stands with a margin to the left edge: arms at x=2 and x=13, body x=3..12.
LEFT, TOP = 3, 4


def blank() -> Grid:
    return [["."] * SIZE for _ in range(SIZE)]


def put(grid: Grid, x: int, y: int, ch: str) -> None:
    if 0 <= x < SIZE and 0 <= y < SIZE:
        grid[y][x] = ch


def glyph(grid: Grid, x: int, y: int, rows: Sequence[str]) -> None:
    for dy, row in enumerate(rows):
        for dx, ch in enumerate(row):
            if ch != ".":
                put(grid, x + dx, y + dy, ch)


def clawd(dy: int = 0, eyes: str = "open", step: bool = False) -> Grid:
    """The fixed silhouette, moved by dy (bob), with the eye shape of the mood; step moves the legs."""
    g = blank()
    left, top = LEFT, TOP + dy
    right, bottom = left + 9, top + 7
    for y in range(top, bottom + 1):
        for x in range(left, right + 1):
            put(g, x, y, "O")
    for y in (top + 3, top + 4):  # arms: always straight out to the sides
        put(g, left - 1, y, "O")
        put(g, right + 1, y, "O")
    for x in (
        (left + 2, left + 4, left + 5, left + 7)
        if step
        else (left + 1, left + 3, left + 6, left + 8)
    ):  # legs
        for y in (bottom + 1, bottom + 2):
            put(g, x, y, "O")
    el, er = left + 2, left + 7
    if eyes == "open":
        for x in (el, er):
            put(g, x, top + 1, "E")
            put(g, x, top + 2, "E")
    elif eyes == "up":  # looking up: eyes one row higher
        for x in (el, er):
            put(g, x, top, "E")
            put(g, x, top + 1, "E")
    elif eyes == "cross":  # x x: something went wrong
        for x in (el, er):
            for dx, dy in ((-1, 1), (1, 1), (0, 2), (-1, 3), (1, 3)):
                put(g, x + dx, top + dy, "E")
    elif eyes == "wide":  # stressed: 2x2 eyes
        for x in (el, el + 1, er - 1, er):
            put(g, x, top + 1, "E")
            put(g, x, top + 2, "E")
    elif eyes == "caret":  # ^ ^
        for x in (el, er):
            put(g, x - 1, top + 2, "E")
            put(g, x, top + 1, "E")
            put(g, x + 1, top + 2, "E")
    elif eyes == "slit":  # focused
        for x in (el, el + 1, er - 1, er):
            put(g, x, top + 2, "E")
    elif eyes in (
        "focus",
        "focus_l",
        "focus_r",
    ):  # concentrated: slit eyes that glance left and right
        dx = {"focus": 0, "focus_l": -1, "focus_r": 1}[eyes]
        for x in (el, el + 1, er - 1, er):
            put(g, x + dx, top + 2, "E")
    elif eyes in ("blink", "closed"):  # a line; asleep a little lower
        row = top + (3 if eyes == "closed" else 2)
        for x in (el - 1, el, el + 1, er - 1, er, er + 1):
            put(g, x, row, "E")
    return g


def moods() -> dict[str, Mood]:
    """Each mood: (frames, frame time in ms). The silhouette never changes; arms are fixed."""
    m: dict[str, Mood] = {}
    # 0 no data: neutral, slow blink
    m["s0"] = ([clawd()] * 7 + [clawd(eyes="blink")], 400)
    # 1 below 25 %: relaxed, bobs, blinks
    m["s1"] = (
        [clawd(), clawd(), clawd(dy=-1), clawd(dy=-1)] * 3 + [clawd(), clawd(eyes="blink")],
        300,
    )
    # 2 from 25 %: content, ^ ^ eyes, slow bob
    m["s2"] = (
        [
            clawd(eyes="caret"),
            clawd(eyes="caret"),
            clawd(dy=-1, eyes="caret"),
            clawd(dy=-1, eyes="caret"),
        ],
        450,
    )
    # 3 from 50 %: concentrated, slit eyes glance left and right (design decision, Nov 2026: no forehead line)
    m["s3"] = (
        [clawd(eyes="focus")] * 3
        + [clawd(eyes="focus_l")] * 2
        + [clawd(eyes="focus")] * 3
        + [clawd(eyes="focus_r")] * 2,
        300,
    )
    # 4 from 75 %: stressed, wide eyes, sweat drop runs down beside the head
    f4 = []
    for y in (1, 3, 5, 7):
        g = clawd(eyes="wide")
        put(g, 14, y, "B")
        put(g, 14, y + 1, "B")
        put(g, 15, y + 1, "B")
        f4.append(g)
    m["s4"] = (f4, 220)
    # stage 4 while Claude works: normal eyes, only the drop shows the stress (design decision, Nov 2026)
    f4w = []
    for y in (1, 3, 5, 7):
        g = clawd(eyes="open")
        put(g, 14, y, "B")
        put(g, 14, y + 1, "B")
        put(g, 15, y + 1, "B")
        f4w.append(g)
    m["s4w"] = (f4w, 220)
    # 5 from 95 %: exhausted, asleep, sunk by 1 px, Z rising
    f5 = []
    for z_y, small in ((3, False), (1, False), (0, True)):
        g = clawd(dy=1, eyes="closed")
        glyph(g, 13, z_y, Z_SMALL if small else Z_BIG)
        f5.append(g)
    m["s5"] = (f5, 600)
    # from 100 %: the same as stage 5; the red number and the full bar say the rest (design decision, Nov 2026:
    # red was not visible at brightness 10). Kept as its own name so the scripts need no special case.
    m["s100"] = m["s5"]
    # the same without the Z, used while Claude works (the thinking dots take the place of the Z)
    quiet = clawd(dy=1, eyes="closed")
    m["s5q"] = ([quiet], 600)
    m["s100q"] = m["s5q"]
    # no data (status page): eyes closed at normal height, no Z, no sinking, a slow blink of nothing at all
    m["nap"] = ([clawd(eyes="blink")], 1000)
    # no data (design decision, Nov 2026): Clawd walks across the display and tows the last value behind him
    m["walk"] = ([clawd(), clawd(dy=-1, step=True)], 220)
    # Claude works: thinking dots run above the head, eyes open
    fw = []
    for n in range(3):
        g = clawd(eyes="open")
        put(g, 5 + 3 * n, 1, "W")
        fw.append(g)
    m["work"] = (fw, 250)
    # Claude waits for you (permission or answer): "!" blinks beside the head
    a = clawd(eyes="wide")
    glyph(a, 14, 0, EXCLAIM)
    m["wait"] = ([a, clawd(eyes="wide")], 500)
    # Claude asks you something or wants a plan approved: "?" blinks beside the head
    q = clawd(eyes="wide")
    glyph(q, 13, 0, QUESTION)
    m["ask"] = ([q, clawd(eyes="wide")], 500)
    # the turn was aborted, refused or ended with an error: x x eyes, no effect
    m["fail"] = ([clawd(eyes="cross")], 1000)
    # Claude is done: content eyes and a white star that twinkles (design decision, Nov 2026, instead of a check mark)
    a1 = clawd(eyes="caret")
    glyph(a1, 11, 0, STAR_BIG)
    a2 = clawd(eyes="caret")
    glyph(a2, 11, 0, STAR_SMALL)
    m["done"] = ([a1, a1, a2], 400)
    return m


# Claude works: dots run above the head, drawn over any mood (frame time 250 ms).
WORK_DOTS = [(5, 1), (8, 1), (11, 1)]
WORK_MS = 250


def with_work(m: dict[str, Mood], mood: str) -> Mood:
    """Preview of the layering rule: the mood's frames with the running dots on top."""
    frames, ms = m[mood]
    n = max(len(frames) * ms // WORK_MS, len(WORK_DOTS))
    out = []
    for i in range(n):
        g = [row[:] for row in frames[(i * WORK_MS // ms) % len(frames)]]
        x, y = WORK_DOTS[i % len(WORK_DOTS)]
        put(g, x, y, "W")
        out.append(g)
    return (out, WORK_MS)
