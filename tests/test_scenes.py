from itertools import pairwise

import pytest

from mycrab import font, scenes
from mycrab.sessions import NightPage, OverviewPage, Page, Session, SessionPage, State
from mycrab.stage import HEIGHT, TEXT_X, WIDTH, Pixels

LONG_TITLE = "FIX THE LOGIN PAGE (PART 2)"


def page(state: State, title: str = "", minutes: int = 30) -> SessionPage:
    return SessionPage(Session("abc123", state, 0, title), state, 60.0 * minutes)


ALL_PAGES: list[Page] = [
    *(page(state, title) for state in State for title in ("", LONG_TITLE)),
    OverviewPage(tuple(State)[:5]),
    NightPage(),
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


def test_one_brick_per_minute_and_a_house_per_full_wall() -> None:
    def seen(minutes: int) -> tuple[int, int]:
        pixels = working(60 * minutes + 30)
        bricks = pixels.count(scenes.BRICK) + pixels.count(scenes.BRICK_DARK)
        return bricks // 8, pixels.count(scenes.LAMP)

    assert [seen(m) for m in (0, 1, 17)] == [(1, 0), (2, 0), (18, 0)]
    assert [seen(m) for m in (18, 35, 36)] == [(1, 1), (18, 1), (1, 2)]
    assert [seen(m)[1] for m in (90, 500)] == [5, 5]


def test_a_full_wall_becomes_a_house_without_a_flash() -> None:
    for full in (18, 36, 90, 108):
        frames = [working(60 * full + step * scenes.TICK_S) for step in range(-5, 15)]
        levels = [brightness(f) for f in frames]
        assert all(abs(a - b) < 0.05 for a, b in pairwise(levels))


def test_every_glyph_is_three_by_five() -> None:
    assert all(len(g) == 5 and all(len(r) == 3 for r in g) for g in font.GLYPHS.values())
