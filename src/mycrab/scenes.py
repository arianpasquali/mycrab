"""Clawd's full-screen scenes. A scene draws one step of TICK_S seconds onto a Stage."""

from mycrab import activities, clawd, font
from mycrab.sessions import OverviewPage, Page, SessionPage, State
from mycrab.stage import TEXT_W, TEXT_X, Pixels, Stage

TICK_S = 0.2
MIN_STEPS = 30  # a page stays at least 6 seconds
SCROLL_PX = 3  # pixels per step
SCROLL_HOLD = 8  # steps a line rests before and after it scrolls
KNOCK_STEPS = 20  # steps of knocking before the title
PARTY_STEPS = 24
MAX_BRICKS = 18
MAX_DOTS = 17

ORANGE, YELLOW, GREEN, SKY, WHITE = 0xFF7A3C, 0xFFD030, 0x40E040, 0x40C8FF, 0xFFFFFF
BRICK, BRICK_DARK, DOOR, WINDOW_OFF = 0xB04830, 0x8A3826, 0x503018, 0x302818
STEEL, CREAM, CLOUD, SMOKE, WOOD = 0xA0B0C0, 0xF0E0C0, 0x707880, 0x707070, 0x906040
PUPIL, SIGN_INK, RIPPLE, STAR, SLEEP = 0x180A04, 0x904010, 0xA08020, 0x9090B0, 0xC8C8FF

BIG_QUESTION = ["XX.", "..X", ".X.", "...", ".X."]
MINI_EXCLAIM = ["XX", "XX", "XX", "..", "XX"]
REQUEST_WORD = {State.WAIT: "WAIT!", State.ASK: "ASK?"}


def page_steps(page: Page) -> int:
    """Steps a page lasts: long enough to read its title once."""
    if not isinstance(page, SessionPage):
        return MIN_STEPS
    read = _read_steps(page.session.title)
    if page.state.needs_you:
        return max(MIN_STEPS, KNOCK_STEPS + read)
    return max(MIN_STEPS, read) if page.state is State.WORK else MIN_STEPS


def draw(page: Page, step: int) -> Pixels:
    stage = Stage()
    if isinstance(page, OverviewPage):
        _overview(stage, step, page.states)
    elif isinstance(page, SessionPage):
        _session(stage, step, page)
    else:
        _night(stage, step)
    return stage.pixels


def _session(stage: Stage, step: int, page: SessionPage) -> None:
    title = page.session.title
    if page.state.needs_you and title:
        step %= KNOCK_STEPS + _read_steps(title)
        if step >= KNOCK_STEPS:
            _request_title(stage, step - KNOCK_STEPS, title, REQUEST_WORD[page.state])
            return
    match page.state:
        case State.WORK:
            _activity(stage, step, page)
        case State.WAIT:
            _knock(stage, step)
        case State.ASK:
            _ask(stage, step)
        case State.DONE:
            _done(stage, step, page.party)
        case State.IDLE:
            _idle(stage, step)
        case State.FAIL:
            _fail(stage, step)


def _read_steps(title: str) -> int:
    overflow = max(0, font.text_width(title) - TEXT_W)
    return 2 * SCROLL_HOLD + -(-overflow // SCROLL_PX)


def _scroll_text(stage: Stage, step: int, text: str) -> None:
    overflow = max(0, font.text_width(text) - TEXT_W)
    shift = min(overflow, max(0, step - SCROLL_HOLD) * SCROLL_PX)
    stage.text(text, 0, WHITE, shift)


def _request_title(stage: Stage, step: int, title: str, word: str) -> None:
    stage.clawd(1, 2, "wide")
    _scroll_text(stage, step, title)
    stage.text(word, 8, YELLOW)


def _work(stage: Stage, step: int, title: str, minutes: int) -> None:
    """Clawd builds a wall, one brick per minute."""
    stage.clawd(0, 2, "open" if step % 30 else "blink")
    swing = step % 6
    if swing in (3, 4):
        stage.dots([(14, 10), (15, 10)], CREAM)
        stage.box(16, 9, 2, 4, STEEL)
    else:
        stage.dots([(14, 9), (15, 8)], CREAM)
        stage.box(14, 5, 4, 2, STEEL)
    if swing == 3:
        stage.dots([(19, 8), (20, 10), (19, 12)], YELLOW)
    for number in range(min(MAX_BRICKS, minutes + 1)):
        row, col = divmod(number, 6)
        color = BRICK if (col + row) % 2 else BRICK_DARK
        stage.box(21 + col * 5 + row % 2, 13 - 3 * row, 4, 2, color)
    _scroll_text(stage, step, title)


def _activity(stage: Stage, step: int, page: SessionPage) -> None:
    """What Claude does right now; the hammer when there is no scene for it."""
    title = page.session.title
    scene = activities.SCENES.get(page.activity)
    if scene is None:
        _work(stage, step, title, page.minutes)
    elif page.activity in activities.FULL_SCREEN:
        scene(stage, page.activity_step)
    else:
        _minutes(stage, page.minutes)
        scene(stage, page.activity_step)
        _scroll_text(stage, step, title)


def _minutes(stage: Stage, minutes: int) -> None:
    """One dot per minute along the bottom."""
    for i in range(min(MAX_DOTS, minutes + 1)):
        stage.dot(TEXT_X + 2 * i, 15, BRICK)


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


def _done(stage: Stage, step: int, party: bool) -> None:
    """The finished house, at first with a jumping Clawd and confetti."""
    _house(stage, 28, lit=True)
    celebrating = party and step < PARTY_STEPS
    jump = (0, 1, 2, 2, 1, 0)[step % 6] if celebrating and step < 18 else 0
    stage.clawd(4, 2 - jump, "caret")
    if celebrating:
        for i, color in enumerate((YELLOW, GREEN, SKY, ORANGE, CREAM, YELLOW, GREEN, SKY)):
            stage.dot(2 + i * 6 + (step // 2 + i) % 2, (step + i * 5) % 24 - 6, color)
    else:
        puff = step // 8 % 2
        stage.dot(39 + puff, 1 - puff, SMOKE)


def _idle(stage: Stage, step: int) -> None:
    _house(stage, 32, lit=True)
    stage.clawd(12, 2, "caret" if step % 25 else "blink")


def _fail(stage: Stage, step: int) -> None:
    """A rain cloud and fallen bricks."""
    stage.clawd(4, 2, "cross")
    stage.box(3, 1, 10, 3, CLOUD)
    stage.box(5, 0, 5, 1, CLOUD)
    for i in range(3):
        stage.dot(1 + 7 * i, 4 + (step // 3 + 4 * i) % 11, SKY)
    for x, y in ((22, 14), (27, 13), (33, 14), (40, 14), (29, 11), (46, 13)):
        stage.box(x, y, 4, 2, BRICK_DARK if x % 2 else BRICK)


def _night(stage: Stage, step: int) -> None:
    """No session: the light is off and Clawd sleeps."""
    _house(stage, 34, lit=False)
    stage.clawd(8, 3, "closed")
    rise = step // 8 % 4
    if rise < 3:
        letter = clawd.Z_SMALL if rise else clawd.Z_BIG
        stage.glyph(22 + rise, 7 - 2 * rise, letter, SLEEP)
    stage.dots([(2, 2), (18, 1), (31, 3)], STAR)
    stage.box(26, 0, 4, 4, CREAM)
    stage.box(25, 0, 3, 3, 0)  # cuts the moon to a crescent
    stage.dim(0.55)


def _house(stage: Stage, x: int, lit: bool) -> None:
    stage.box(x, 9, 15, 7, BRICK)
    for row in range(5):
        stage.box(x + 5 - row, 4 + row, 5 + 2 * row, 1, BRICK_DARK)
    stage.box(x + 11, 3, 2, 6, BRICK_DARK)
    stage.box(x + 2, 11, 3, 3, YELLOW if lit else WINDOW_OFF)
    stage.box(x + 9, 11, 3, 5, DOOR)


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
    match state:
        case State.FAIL:
            stage.box(x + 2, y - 4, 4, 2, CLOUD)
        case State.WAIT:
            stage.glyph(x + 3, 0, MINI_EXCLAIM, YELLOW)
        case State.ASK:
            stage.glyph(x + 2, 1, clawd.QUESTION, YELLOW)
        case State.WORK:
            stage.box(x + 7, y - 2 + 2 * (half % 2), 2, 2, STEEL)
        case State.DONE:
            stage.dots([(x + 3, y - 3), (x + 4, y - 2), (x + 5, y - 3), (x + 6, y - 4)], GREEN)
