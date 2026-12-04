"""Clawd's full-screen scenes. A scene draws one step of TICK_S seconds onto a Stage."""

from datetime import date

from mycrab import clawd, font
from mycrab.sessions import OverviewPage, Page, SessionPage, State, WeekPage
from mycrab.stage import WIDTH, Pixels, Stage

TICK_S = 0.2
PAGE_STEPS = 100  # a page stays 20 seconds
BLINK_STEPS = 25  # steps between two blinks
READ_STEPS = 16  # steps a request's title stays
TITLE_CHARS = 8  # letters that fit on a line beside Clawd; a title never moves
TITLE_LINES = 2
TAP_STEPS = 15  # steps between two taps of the hammer
KNOCK_STEPS = 20  # steps of knocking before the title
ROW_BRICKS, WALL_ROWS = 6, 4
HOLE = frozenset([(1, 2), (2, 2), (2, 3), (3, 1), (3, 2), (3, 3), (3, 4)])  # row, column
NIGHT_LIGHT = 0.55
BAR_X, BAR_W, DAY_W = 2, 48, 7  # seven days of 6 pixels and a gap

ORANGE, YELLOW, GREEN, SKY, WHITE = 0xFF7A3C, 0xFFD030, 0x40E040, 0x40C8FF, 0xFFFFFF
BRICK, BRICK_DARK, DOOR, WINDOW_OFF = 0xB04830, 0x8A3826, 0x503018, 0x302818
STEEL, CREAM, WOOD = 0xA0B0C0, 0xF0E0C0, 0x906040
PUPIL, SIGN_INK, RIPPLE, STAR, SLEEP = 0x180A04, 0x904010, 0xA08020, 0x9090B0, 0xC8C8FF

XMAS_RED, PINE, PINE_DARK, TRUNK, SNOW, FLAKE = (
    0xD02828,
    0x2E8B3E,
    0x206830,
    0x704020,
    0xC8D0DC,
    0x8890A8,
)
FLAKES = [(3, 0), (11, 5), (19, 9), (27, 2), (35, 12), (43, 7), (49, 3)]
BULBS = [XMAS_RED, YELLOW, PINE, 0x40A0FF]

ON_PACE, TOO_FAST, UNUSED = 0xC8B890, 0xE03030, 0x383028

BIG_QUESTION = ["XX.", "..X", ".X.", "...", ".X."]
PERCENT = ["XX..X", "XX.X.", "..X..", ".X.XX", "X..XX"]
MINI_EXCLAIM = ["XX", "XX", "XX", "..", "XX"]
SMALL_WORDS = frozenset(["A", "AN", "AND", "FOR", "IN", "OF", "ON", "THE", "TO", "WITH"])


def page_steps(page: Page) -> int:
    """Steps a page lasts: a request only until its title was seen once."""
    waiting = isinstance(page, SessionPage) and page.state.needs_you
    return KNOCK_STEPS + READ_STEPS if waiting else PAGE_STEPS


def festive(day: date) -> bool:
    """December up to Epiphany: Christmas on the clock."""
    return day.month == 12 or (day.month == 1 and day.day <= 6)


def draw(page: Page, step: int, festive: bool = False) -> Pixels:
    stage = Stage(festive)
    if isinstance(page, OverviewPage):
        _overview(stage, step, page.states)
    elif isinstance(page, SessionPage):
        _session(stage, step, page)
    elif isinstance(page, WeekPage):
        _week(stage, step, page)
    else:
        _night(stage, step)
    return stage.pixels


def _session(stage: Stage, step: int, page: SessionPage) -> None:
    title = page.session.title
    if page.state.needs_you and title:
        step %= KNOCK_STEPS + READ_STEPS
        if step >= KNOCK_STEPS:
            _request_title(stage, title)
            return
    match page.state:
        case State.WORK:
            _work(stage, step, page.worked)
        case State.WAIT:
            _knock(stage, step)
        case State.ASK:
            _ask(stage, step)
        case State.DONE:
            _done(stage, step)
        case State.IDLE:
            _idle(stage, step)
        case State.FAIL:
            _fail(stage, step)


def title_lines(title: str) -> list[str]:
    """The first words that fit on the lines, without small words."""
    words = title.split()
    lines: list[str] = []
    for word in [w for w in words if w not in SMALL_WORDS] or words:
        joined = f"{lines[-1]} {word}" if lines else word
        if lines and len(joined) <= TITLE_CHARS:
            lines[-1] = joined
        elif len(lines) < TITLE_LINES:
            lines.append(word[:TITLE_CHARS])
        else:
            break
    return lines


def _request_title(stage: Stage, title: str) -> None:
    stage.clawd(1, 2, "wide")
    lines = title_lines(title)
    for i, line in enumerate(lines):
        stage.text(line, 7 * i + (3 if len(lines) > 1 else 7), WHITE)


def _work(stage: Stage, step: int, worked: float) -> None:
    """Clawd builds a wall, one brick per minute."""
    stage.clawd(0, 2, "open" if step % BLINK_STEPS else "blink")
    swing = step % TAP_STEPS
    if swing in (10, 11):
        stage.dots([(14, 10), (15, 10)], CREAM)
        stage.box(16, 9, 2, 4, STEEL)
    else:
        stage.dots([(14, 9), (15, 8)], CREAM)
        stage.box(14, 5, 4, 2, STEEL)
    if swing == 10:
        stage.dots([(19, 8), (20, 10), (19, 12)], YELLOW)
    _wall(stage, worked)
    _snow(stage, step)


def _wall(stage: Stage, worked: float) -> None:
    """One brick per minute; a wall higher than the screen slides down for each new row."""
    newest = int(worked) // 60
    top = newest // ROW_BRICKS
    down = 3 * max(0, top - WALL_ROWS + 1)
    if down:  # a pixel per step, when the row begins
        down -= max(0, 3 - int((worked - 60 * ROW_BRICKS * top) / TICK_S))
    for row in range(max(0, top - WALL_ROWS), top + 1):
        for col in range(newest % ROW_BRICKS + 1 if row == top else ROW_BRICKS):
            x, y = 21 + col * 5 + row % 2, 13 - 3 * row + down
            if stage.festive:  # a present with a ribbon
                stage.box(x, y, 4, 2, XMAS_RED if (col + row) % 2 else PINE)
                stage.box(x + 1, y, 1, 2, YELLOW)
            else:
                stage.box(x, y, 4, 2, BRICK if (col + row) % 2 else BRICK_DARK)


def _knock(stage: Stage, step: int) -> None:
    """Clawd close to the glass, knocking slowly."""
    stage.box(5, 2, 22, 14, ORANGE)
    for x in (9, 18):
        stage.box(x, 4, 5, 6, PUPIL)
        stage.box(x + step // 10 % 2 * 2, 5, 3, 3, CREAM)
    stage.box(0, 9, 5, 4, ORANGE)
    stage.box(27, 9, 5, 3, ORANGE)
    beat = step % 15
    if beat in (3, 4, 7, 8):
        stage.box(31, 6, 6, 6, ORANGE)
    else:
        stage.box(30, 7, 4, 4, ORANGE)
    if beat in (4, 5, 8, 9):
        stage.dots([(38, 4), (39, 6), (39, 8), (39, 10), (38, 12)], RIPPLE)
    stage.box(44, 1, 4, 9, YELLOW)
    stage.box(44, 12, 4, 3, YELLOW)


def _ask(stage: Stage, step: int) -> None:
    """Clawd holds up a sign."""
    stage.clawd(1 + step // 8 % 2, 2, "wide")
    stage.box(24, 11, 2, 5, WOOD)
    stage.box(16, 0, 18, 12, CREAM)
    stage.glyph(22, 1, BIG_QUESTION, SIGN_INK, scale=2)
    for i in range(step // 3 % 4):
        stage.box(38 + 4 * i, 13, 2, 2, YELLOW)


def _done(stage: Stage, step: int) -> None:
    """A happy Clawd; at Christmas beside a little tree."""
    if not stage.festive:
        stage.clawd(18, 2, "caret")
        return
    stage.clawd(8, 2, "caret")
    for row in range(8):
        width = 1 + 2 * ((row + 1) // 2)
        stage.box(39 - width // 2, 4 + row, width, 1, PINE if row % 2 else PINE_DARK)
    stage.box(38, 12, 3, 3, TRUNK)
    stage.glyph(38, 1, [".X.", "XXX", ".X."], YELLOW)
    for i, (x, y) in enumerate([(38, 7), (41, 9), (37, 10), (40, 6), (42, 11)]):
        stage.dot(x, y, BULBS[(i + step // 10) % 3])


def _idle(stage: Stage, step: int) -> None:
    _house(stage, 32, lit=True, step=step)
    stage.clawd(12, 2, "caret" if step % BLINK_STEPS else "blink")
    _snow(stage, step)


def _fail(stage: Stage, step: int) -> None:
    """The wall has a hole, and Clawd sweats."""
    stage.clawd(0, 2, "cross")
    for row in range(WALL_ROWS):
        for col in range(ROW_BRICKS):
            if (row, col) not in HOLE:
                color = BRICK if (col + row) % 2 else BRICK_DARK
                stage.box(21 + col * 5 + row % 2, 13 - 3 * row, 4, 2, color)
    stage.dot(16, 2 + step % 20, SKY)


def _night(stage: Stage, step: int) -> None:
    """No session: the light is off and Clawd sleeps."""
    _house(stage, 34, lit=False, step=step)
    stage.clawd(8, 3, "closed")
    rise = step // 8 % 4
    if rise < 3:
        letter = clawd.Z_SMALL if rise else clawd.Z_BIG
        stage.glyph(22 + rise, 7 - 2 * rise, letter, SLEEP)
    stage.dots([(2, 2), (18, 1), (31, 3)], STAR)
    stage.box(26, 0, 4, 4, CREAM)
    stage.box(25, 0, 3, 3, 0)  # cuts the moon to a crescent
    _snow(stage, step)
    stage.dim(NIGHT_LIGHT)


def _week(stage: Stage, step: int, page: WeekPage) -> None:
    """Clawd stands on today. Cream is used up to today, red is used ahead of it."""
    used = page.used / 100
    eyes = "closed" if used >= 1 or page.asleep else "open" if used > page.passed else "caret"
    middle = min(WIDTH - 6, max(6, round(BAR_X + BAR_W * page.passed)))
    stage.clawd(middle - 8, -1, eyes if page.asleep or step % BLINK_STEPS else "blink")
    digits = str(min(100, round(page.used)))
    number_w = font.GLYPH_STEP * len(digits)
    left = WIDTH - 1 - number_w - len(PERCENT[0]) if page.passed <= 0.5 else 1
    for i, char in enumerate(digits):
        stage.glyph(left + font.GLYPH_STEP * i, 1, font.GLYPHS[char], WHITE)
    stage.glyph(left + number_w, 1, PERCENT, WHITE)
    for x in range(BAR_W):
        if x % DAY_W == DAY_W - 1:
            continue
        part = (x + 0.5) / BAR_W
        color = UNUSED if part > used else ON_PACE if part <= page.passed else TOO_FAST
        stage.box(BAR_X + x, 13, 1, 2, color)
    if page.asleep:
        rise = step // 8 % 4
        if rise < 3:
            letter = clawd.Z_SMALL if rise else clawd.Z_BIG
            beside = middle + 7 if page.passed <= 0.5 else middle - 9
            stage.glyph(beside, 6 - 2 * rise, letter, SLEEP)
        stage.dim(NIGHT_LIGHT)


def _snow(stage: Stage, step: int) -> None:
    """At Christmas: a few slow flakes behind everything, and snow on the ground."""
    if not stage.festive:
        return
    for i, (fx, start) in enumerate(FLAKES):
        x, y = fx + (step // 12 + i) % 2, (start + step // 4) % 16
        if stage.pixels[y * WIDTH + x] == 0:
            stage.dot(x, y, FLAKE)
    for x in range(WIDTH):
        if stage.pixels[15 * WIDTH + x] == 0:
            stage.dot(x, 15, SNOW)


def _house(stage: Stage, x: int, lit: bool, step: int = 0) -> None:
    stage.box(x, 9, 15, 7, BRICK)
    for row in range(5):
        stage.box(x + 5 - row, 4 + row, 5 + 2 * row, 1, BRICK_DARK)
    stage.box(x + 11, 3, 2, 6, BRICK_DARK)
    stage.box(x + 2, 11, 3, 3, YELLOW if lit else WINDOW_OFF)
    stage.box(x + 9, 11, 3, 5, DOOR)
    if not stage.festive:
        return
    for row in range(5):  # snow on the roof
        stage.dots([(x + 5 - row, 4 + row), (x + 9 + row, 4 + row)], WHITE)
    stage.box(x + 5, 4, 5, 1, WHITE)
    stage.box(x + 11, 3, 2, 1, WHITE)
    for k in range(0, 15, 2):  # lights under the roof
        stage.dot(x + k, 9, BULBS[(k // 2 + step // 10) % 4] if (k // 2 + step // 10) % 3 else WOOD)
    stage.box(x + 9, 12, 3, 1, PINE)  # a wreath on the door


def _overview(stage: Stage, step: int, states: tuple[State, ...]) -> None:
    for i, state in enumerate(states):
        _mini(stage, 1 + i * 10, state, step + i)


def _mini(stage: Stage, x: int, state: State, step: int) -> None:
    half = step // 2
    hop = {State.WORK: half % 2, State.WAIT: (0, 1, 2, 1)[half % 4]}.get(state, 0)
    y = 9 - hop
    stage.box(x + 1, y, 6, 5, ORANGE)
    stage.box(x, y + 2, 8, 1, ORANGE)
    stage.dots([(x + leg, y + 5) for leg in (1, 3, 4, 6)], ORANGE)
    if state is State.IDLE:  # closed eyes
        stage.box(x + 1, y + 1, 2, 1, 0)
        stage.box(x + 4, y + 1, 2, 1, 0)
    else:
        stage.dots([(x + 2, y + 1), (x + 5, y + 1)], 0)
    if stage.festive:
        stage.mini_hat(x, y)
    top = y - 2 if stage.festive else y  # the tick and the drop go above the hat
    match state:
        case State.FAIL:
            stage.box(x + 3, top - 4, 2, 3, SKY)
        case State.WAIT:
            stage.glyph(x + 3, 0, MINI_EXCLAIM, YELLOW)
        case State.ASK:
            stage.glyph(x + 2, 1, clawd.QUESTION, YELLOW)
        case State.WORK:
            stage.box(x + 7, y - 2 + 2 * (half % 2), 2, 2, STEEL)
        case State.DONE:
            stage.dots(
                [(x + 3, top - 3), (x + 4, top - 2), (x + 5, top - 3), (x + 6, top - 4)], GREEN
            )
