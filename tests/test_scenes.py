from datetime import date
from itertools import pairwise

import pytest

from mycrab import font, scenes
from mycrab.sessions import NightPage, OverviewPage, Page, Session, SessionPage, State, WeekPage
from mycrab.stage import HEIGHT, TEXT_X, WIDTH, Pixels

LONG_TITLE = "FIX THE LOGIN PAGE (PART 2)"


def page(state: State, title: str = "", minutes: int = 30) -> SessionPage:
    return SessionPage(Session("abc123", state, 0, title), state, 60.0 * minutes)


ALL_PAGES: list[Page] = [
    *(page(state, title) for state in State for title in ("", LONG_TITLE)),
    OverviewPage(tuple(State)[:5]),
    NightPage(),
    *(
        WeekPage(used, passed, asleep)
        for used in (0, 26, 250)
        for passed in (0, 0.5, 0.51, 1)
        for asleep in (False, True)
    ),
]


def brightness(pixels: Pixels) -> float:
    return sum((p >> 16) + (p >> 8 & 255) + (p & 255) for p in pixels) / (765 * len(pixels))


@pytest.mark.parametrize("shown", ALL_PAGES, ids=str)
def test_every_step_is_a_full_valid_picture(shown: Page) -> None:
    for step in range(120):
        pixels = scenes.draw(shown, step)
        assert len(pixels) == WIDTH * HEIGHT
        assert all(0 <= p <= 0xFFFFFF for p in pixels)


@pytest.mark.parametrize(
    "shown", [p for p in ALL_PAGES if not (isinstance(p, SessionPage) and p.session.title)], ids=str
)
def test_scenes_never_flash(shown: Page) -> None:
    levels = [brightness(scenes.draw(shown, step)) for step in range(80)]
    assert all(abs(a - b) < 0.05 for a, b in pairwise(levels))


@pytest.mark.parametrize(
    ("title", "lines"),
    [
        ("FIX LOGIN PAGE", ["FIX", "LOGIN"]),
        ("ADD THE NEW API TO IT", ["ADD NEW", "API IT"]),
        ("REFACTORING", ["REFACTOR"]),
        ("TO THE", ["TO THE"]),
        ("", []),
    ],
)
def test_a_title_becomes_its_first_words(title: str, lines: list[str]) -> None:
    assert scenes.title_lines(title) == lines


def test_the_week_is_red_only_ahead_of_today() -> None:
    def count(used: float, color: int) -> int:
        return scenes.draw(WeekPage(used, 0.5), 1).count(color)

    assert count(0, scenes.ON_PACE) == count(50, scenes.TOO_FAST) == 0
    assert count(50, scenes.ON_PACE) == count(80, scenes.ON_PACE) > 0
    assert count(80, scenes.TOO_FAST) > count(60, scenes.TOO_FAST) > 0
    assert count(100, scenes.UNUSED) == 0 < count(80, scenes.UNUSED)


@pytest.mark.parametrize(
    ("day", "festive"),
    [
        (date(2026, 11, 30), False),
        (date(2026, 12, 1), True),
        (date(2027, 1, 6), True),
        (date(2027, 1, 7), False),
    ],
)
def test_christmas_is_for_december_up_to_epiphany(day: date, festive: bool) -> None:
    assert scenes.festive(day) is festive


@pytest.mark.parametrize("shown", ALL_PAGES, ids=str)
def test_christmas_never_flashes(shown: Page) -> None:
    levels = [brightness(scenes.draw(shown, step, festive=True)) for step in range(80)]
    if not (isinstance(shown, SessionPage) and shown.session.title):
        assert all(abs(a - b) < 0.05 for a, b in pairwise(levels))
    knocking = isinstance(shown, SessionPage) and shown.state is State.WAIT  # Clawd up close
    assert (scenes.draw(shown, 3, festive=True) == scenes.draw(shown, 3)) is knocking


def test_at_christmas_the_wall_is_presents_in_the_snow() -> None:
    plain, festive = (scenes.draw(page(State.WORK), 3, festive=f) for f in (False, True))
    assert scenes.BRICK in plain and scenes.SNOW not in plain
    assert scenes.BRICK not in festive and scenes.PINE in festive and scenes.SNOW in festive


def test_working_shows_no_text() -> None:
    assert scenes.draw(page(State.WORK, LONG_TITLE), 0) == scenes.draw(page(State.WORK), 0)


def test_a_request_shows_its_title_before_the_page_changes() -> None:
    shown = page(State.WAIT, LONG_TITLE)
    last = scenes.draw(shown, scenes.page_steps(shown) - 1)
    assert scenes.WHITE in last
    untitled = page(State.WAIT)
    for step in range(scenes.page_steps(untitled)):
        assert scenes.WHITE not in scenes.draw(untitled, step)


@pytest.mark.parametrize("state", [State.WORK, State.DONE, State.IDLE])
def test_no_fuss_unless_claude_needs_you(state: State) -> None:
    frames = [scenes.draw(page(state, LONG_TITLE), step) for step in range(60)]
    assert sum(a != b for a, b in pairwise(frames)) <= 15


def test_text_fits_beside_clawd() -> None:
    assert TEXT_X + font.GLYPH_STEP * scenes.TITLE_CHARS - 1 <= WIDTH


def working(seconds: float) -> Pixels:
    shown = SessionPage(Session("abc123", State.WORK, 0, ""), State.WORK, seconds)
    return scenes.draw(shown, 0)


def test_one_brick_per_minute_and_the_top_row_stays_in_view() -> None:
    def seen(minutes: int) -> int:
        pixels = working(60 * minutes + 30)
        return (pixels.count(scenes.BRICK) + pixels.count(scenes.BRICK_DARK)) // 8

    assert [seen(m) for m in (0, 1, 23)] == [1, 2, 24]
    # three full rows and the new one
    assert [seen(m) for m in (24, 29, 30, 6000, 6005)] == [19, 24, 19, 19, 24]


def test_a_high_wall_slides_a_pixel_at_a_time_without_a_flash() -> None:
    for start in (24, 30, 600):
        frames = [working(60 * start + step * scenes.TICK_S) for step in range(-5, 15)]
        levels = [brightness(f) for f in frames]
        assert all(abs(a - b) < 0.05 for a, b in pairwise(levels))
        assert 3 <= sum(a != b for a, b in pairwise(frames)) <= 5


def test_every_glyph_is_three_by_five() -> None:
    assert all(len(g) == 5 and all(len(r) == 3 for r in g) for g in font.GLYPHS.values())
