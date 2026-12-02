"""Claude thinks: two full-screen stories in which Clawd makes an idea."""

import math
from itertools import pairwise

from mycrab.stage import Stage

STORY_STEPS = 30

ORANGE, YELLOW, WHITE, SALT = 0xFF7A3C, 0xFFD030, 0xF4F4F0, 0xFFFFFF
STEEL, IRON, IRON_DARK, SHINE, GREY = 0xA0B0C0, 0x506070, 0x405060, 0x8090A0, 0x707880
HAT_BAND, WOOD, STEAM, RAY, KNOB = 0xC8C8C0, 0xC09060, 0x58584C, 0xA08020, 0xD04030
SOUP_RAW, SOUP_READY, FLAMES = 0x50A030, 0xF0B020, (0xF07020, 0xC04010)
POTION, GLOW, BUBBLE = 0xB040E0, 0xF8D040, 0xE0A0FF
PIPE, STRAP, LENS, GLASS, GLASS_LIT = 0x384450, 0x303840, 0x40C8FF, 0x607080, 0xC0B070
FLASK_INSIDE, BULB_INSIDE, HIGHLIGHT = 0x100818, 0x0C1014, 0xFFF0B0


def think(stage: Stage, step: int) -> None:
    """The stories take turns."""
    story, step = divmod(step, STORY_STEPS)
    (_machine if story % 2 else _chef)(stage, step)


def _chef(stage: Stage, step: int) -> None:
    """Stir, taste, not yet, a pinch of salt, stir again, an idea."""
    tasting, unhappy, salting = 10 <= step < 14, 14 <= step < 17, 17 <= step < 20
    done = step >= 25
    shake = (1, -1, 1)[step - 14] if unhappy else 0
    if done:
        eyes = "caret"
    elif tasting:
        eyes = "closed"
    else:
        eyes = "cross" if unhappy else "focus_r"
    stage.clawd(6 + shake, 2, eyes)
    stage.box(10 + shake, 1, 8, 3, WHITE)
    stage.box(9 + shake, 2, 10, 1, WHITE)
    stage.box(11 + shake, 4, 6, 2, HAT_BAND)

    soup = _mix(SOUP_RAW, SOUP_READY, (step - 19) / 5)
    _pot(stage, step, soup)
    if done:
        _small_bulb(stage, 34, max(1, 6 - 2 * (step - 24)))
        stage.dots([(31, 3), (40, 3), (31, 0), (40, 0)], RAY if step > 25 else 0)
        return
    _steam(stage, step, soup)
    if tasting or unhappy:
        stage.box(20 + shake, 10, 3, 1, ORANGE)
        stage.box(22 + shake, 7, 1, 3, WOOD)
        stage.box(19 + shake, 8, 3, 1, soup)
    elif salting:
        _line(stage, (20, 9), (25, 4), ORANGE)
        stage.dots([(26 + i * 3, 4 + step - 17 + i % 2) for i in range(4)], SALT)
    else:
        ladle = 32 + round(4 * math.sin(step * 1.05))
        _line(stage, (20, 9), (ladle - 1, 4), ORANGE)
        stage.box(ladle, 2, 1, 5, WOOD)
        stage.box(ladle - 1, 3, 2, 1, ORANGE)


def _pot(stage: Stage, step: int, soup: int) -> None:
    for i in range(5):
        flicker = (step // 3 + i) % 2
        stage.dot(27 + 4 * i + flicker, 15, FLAMES[flicker])
    stage.box(25, 7, 22, 1, STEEL)
    stage.box(26, 7, 20, 1, soup)
    stage.box(25, 8, 22, 5, IRON)
    stage.box(26, 13, 20, 1, IRON_DARK)
    stage.box(27, 9, 1, 3, SHINE)
    stage.box(23, 9, 2, 1, STEEL)
    stage.box(47, 9, 2, 1, STEEL)


def _steam(stage: Stage, step: int, soup: int) -> None:
    for i in range(3):
        rise = (step + i * 4) % 12
        if rise < 10:
            stage.dot(30 + i * 5 + round(math.sin((rise + i) / 2)), 6 - rise // 2, STEAM)
        bubble = (step + 3 * i) % 9
        if bubble < 3:
            stage.box(29 + 6 * i, 6 - bubble // 2, 1 + bubble % 2, 1, _mix(soup, WHITE, 0.35))


def _small_bulb(stage: Stage, x: int, y: int) -> None:
    stage.box(x, y, 4, 3, YELLOW)
    stage.box(x + 1, y, 2, 1, HIGHLIGHT)
    stage.box(x + 1, y + 3, 2, 1, YELLOW)
    stage.box(x + 1, y + 4, 2, 1, GREY)


def _corners_to_path(corners: list[tuple[int, int]]) -> list[tuple[int, int]]:
    path = []
    for (x0, y0), (x1, y1) in pairwise(corners):
        length = max(abs(x1 - x0), abs(y1 - y0))
        path += [
            (x0 + (x1 - x0) * i // length, y0 + (y1 - y0) * i // length) for i in range(length)
        ]
    return path


PIPES = _corners_to_path(
    [
        *((25, 8), (25, 2), (29, 2), (29, 12), (32, 12), (32, 2)),
        *((35, 2), (35, 12), (38, 12), (38, 14), (45, 14)),
    ]
)


def _machine(stage: Stage, step: int) -> None:
    """Clawd pumps; the idea runs through the pipes and fills a big bulb."""
    done = step >= 23
    down = 0 if done else step // 2 % 2
    stage.clawd(0, 2, "caret" if done else "open")
    if not done:
        stage.box(3, 7, 10, 1, STRAP)
        for x in (4, 9):
            stage.box(x, 6, 4, 4, STEEL)
            stage.box(x + 1, 7, 2, 2, LENS)
    stage.box(17, 7 + 2 * down, 3, 1, KNOB)
    stage.box(18, 8 + 2 * down, 1, 4, STEEL)
    stage.box(16, 11, 5, 5, IRON)
    _line(stage, (14, 9), (17, 7 + 2 * down), ORANGE)

    stage.box(24, 7, 3, 2, STEEL)
    stage.box(22, 9, 7, 6, STEEL)
    stage.box(23, 9, 5, 5, FLASK_INSIDE)
    stage.box(23, 10 + down, 5, 4 - down, POTION)
    stage.box(21, 15, 9, 1, IRON_DARK)
    stage.dots([(24 + step // 2 % 3, 11), (26 - step // 3 % 2, 12)], BUBBLE)

    stage.dots(PIPES, PIPE)
    if not done:
        for i, point in enumerate(PIPES):
            if (i - 2 * step) % 12 < 4 and i < 4.4 * step:
                stage.dot(*point, _mix(POTION, GLOW, i / len(PIPES)))
    _big_bulb(stage, step, done)


def _big_bulb(stage: Stage, step: int, done: bool) -> None:
    level = min(11, max(0, (step - 5) * 11 // 17))
    if step >= 27:  # empties before the story ends, so nothing jumps
        level = 11 - 3 * (step - 26)
    idea = _mix(POTION, GLOW, step / 20)
    for y in range(11):
        for x in range(41, 52):
            distance = math.hypot(x - 46, y - 5)
            if distance > 5.4:
                continue
            if distance > 4.4:
                stage.dot(x, y, GLASS_LIT if done else GLASS)
            else:
                stage.dot(x, y, idea if 11 - y <= level else BULB_INSIDE)
    if done and step < 27:
        stage.box(44, 3, 2, 2, HIGHLIGHT)
    else:
        stage.dots([(43, 3), (44, 2)], STEEL)
    stage.box(44, 11, 5, 1, STEEL)
    stage.box(44, 12, 5, 1, GREY)
    stage.box(45, 13, 3, 1, STEEL)


def _line(stage: Stage, start: tuple[int, int], end: tuple[int, int], color: int) -> None:
    (x0, y0), (x1, y1) = start, end
    length = max(abs(x1 - x0), abs(y1 - y0), 1)
    for i in range(length + 1):
        stage.dot(round(x0 + (x1 - x0) * i / length), round(y0 + (y1 - y0) * i / length), color)


def _mix(a: int, b: int, share: float) -> int:
    """The color between `a` and `b`; `share` counts from 0 to 1."""
    share = min(1.0, max(0.0, share))
    return sum(
        round((a >> bits & 255) * (1 - share) + (b >> bits & 255) * share) << bits
        for bits in (16, 8, 0)
    )
