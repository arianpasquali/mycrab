from itertools import pairwise

import pytest

from quotacrab import font, scenes
from quotacrab.sessions import NightPage, OverviewPage, Page, Session, SessionPage, State
from quotacrab.stage import HEIGHT, TEXT_W, TEXT_X, WIDTH, Pixels

LONG_TITLE = "FIX THE LOGIN PAGE (PART 2)"


def page(state: State, title: str = "", minutes: int = 30, party: bool = True) -> SessionPage:
    return SessionPage(Session("abc123", state, 0, title), state, minutes, party)


ALL_PAGES: list[Page] = [
    *(page(state, title) for state in State for title in ("", LONG_TITLE)),
    page(State.DONE, party=False),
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


@pytest.mark.parametrize("state", [State.WORK, State.WAIT, State.ASK])
def test_a_long_title_is_read_to_its_end_before_the_page_changes(state: State) -> None:
    shown = page(state, LONG_TITLE)
    last = scenes.page_steps(shown) - 1
    top = slice(0, 5 * WIDTH)
    overflow = font.text_width(LONG_TITLE) - TEXT_W
    assert overflow > 0
    expected = {
        TEXT_X + TEXT_W - 3 + dx + row * WIDTH
        for row, bits in enumerate(font.GLYPHS[LONG_TITLE[-1]])
        for dx, bit in enumerate(bits)
        if bit == "#"
    }
    lit = {i for i, p in enumerate(scenes.draw(shown, last)[top]) if p == scenes.WHITE}
    assert expected <= lit


def test_text_never_runs_into_clawd() -> None:
    for step in range(60):
        with_text = scenes.draw(page(State.WORK, LONG_TITLE), step)
        without = scenes.draw(page(State.WORK), step)
        for row in range(HEIGHT):
            left = slice(row * WIDTH, row * WIDTH + TEXT_X)
            assert with_text[left] == without[left]


def test_one_brick_per_minute_up_to_the_limit() -> None:
    def bricks(minutes: int) -> int:
        pixels = scenes.draw(page(State.WORK, minutes=minutes), 0)
        return sum(p in (scenes.BRICK, scenes.BRICK_DARK) for p in pixels) // 8

    assert [bricks(m) for m in (0, 1, 17, 18, 500)] == [1, 2, 18, 18, 18]


def test_every_glyph_is_three_by_five() -> None:
    assert all(len(g) == 5 and all(len(r) == 3 for r in g) for g in font.GLYPHS.values())
