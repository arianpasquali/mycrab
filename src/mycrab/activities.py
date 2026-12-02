"""What Clawd does while Claude thinks or uses a tool. The title has rows 0 to 4."""

from collections.abc import Callable

from mycrab import font
from mycrab.sessions import Activity
from mycrab.stage import Stage
from mycrab.thinking import think

ORANGE, YELLOW, GREEN, SKY = 0xFF7A3C, 0xFFD030, 0x40E040, 0x40C8FF
CREAM, GREY, DARK, STEEL, BRICK = 0xF0E0C0, 0x707880, 0x303840, 0xA0B0C0, 0xB04830

READ_LINE, READ_STEPS = "READ THE BOOK", 30  # made-up words, never from a file

type Scene = Callable[[Stage, int], None]

CONTINENTS = {
    (1, 1),
    (2, 1),
    (1, 2),
    (2, 3),
    (4, 2),
    (5, 2),
    (5, 3),
    (4, 4),
    (8, 2),
    (9, 3),
    (8, 4),
    (9, 4),
}
CODE = ((0, 5, SKY), (6, 9, CREAM), (2, 8, GREEN), (11, 6, CREAM), (2, 12, YELLOW), (0, 3, SKY))


def read(stage: Stage, step: int) -> None:
    """Clawd walks along a line of letters and eats it; then a new line is typed."""
    step %= READ_STEPS
    x = 2 * step - 12
    for i, letter in enumerate(READ_LINE):
        left = 1 + 4 * i
        if left > x + 9 and i <= 2 * step + 1:
            for dy, row in enumerate(font.GLYPHS.get(letter, ())):
                for dx, bit in enumerate(row):
                    if bit == "#" and left + dx >= x + 12:
                        stage.dot(left + dx, 9 + dy, CREAM)
    stage.clawd(x, 2, "open")
    if step // 2 % 2:
        stage.box(x + 9, 11, 3, 1, 0)
    else:
        for down, depth in enumerate((2, 4, 5, 4, 2)):
            stage.box(x + 14 - depth, 9 + down, depth, 1, 0)


def search(stage: Stage, step: int) -> None:
    """A magnifying glass sweeps over lines and lights them up."""
    stage.clawd(0, 2, "open")
    x = 20 + (step % 48 if step % 48 < 24 else 48 - step % 48)
    for row in range(4):
        for col in range(20, 50):
            if (col * 7 + row * 5) % 6:
                stage.dot(
                    col, 6 + 2 * row, YELLOW if row in (1, 2) and x + 1 <= col <= x + 4 else DARK
                )
    stage.dots([(x + 1, 6), (x + 2, 6), (x + 3, 6), (x + 4, 6)], STEEL)
    stage.dots([(x + 1, 11), (x + 2, 11), (x + 3, 11), (x + 4, 11)], STEEL)
    stage.box(x, 7, 1, 4, STEEL)
    stage.box(x + 5, 7, 1, 4, STEEL)
    stage.dots([(x + 6, 11), (x + 7, 12), (x + 8, 13)], ORANGE)


def edit(stage: Stage, step: int) -> None:
    """Lines of code appear behind a pencil, then it takes them back."""
    stage.clawd(0, 2, "focus_r")
    grown = 2 * step % 120
    left = min(grown, 120 - grown)
    pencil = (20, 8)
    for i, (indent, width, color) in enumerate(CODE):
        shown = min(width, left)
        y, x = 8 + i // 2 * 2, 20 + indent + (i % 2) * 5
        stage.box(x, y, shown, 1, color)
        if shown:
            pencil = (x + shown, y)
        left = max(0, left - width)
    stage.dots([pencil, (pencil[0] + 1, pencil[1] - 1), (pencil[0] + 2, pencil[1] - 2)], ORANGE)


def run(stage: Stage, step: int) -> None:
    """A terminal: a prompt, then output lines move up."""
    stage.clawd(0, 2, "open")
    stage.box(20, 6, 30, 8, DARK)
    stage.box(21, 7, 28, 6, 0x0A0E12)
    scroll = step // 4
    for row in range(2):
        stage.box(26, 8 + 2 * row, 5 + (scroll + row) * 7 % 15, 1, GREEN)
    stage.dots([(22, 8), (23, 9), (22, 10)], GREEN)
    stage.box(26, 12, 3, 1, CREAM)


def web(stage: Stage, step: int) -> None:
    """A turning globe that sends out a signal."""
    stage.clawd(0, 2, "open")
    for row, (start, width) in enumerate(
        ((2, 5), (1, 7), (0, 9), (0, 9), (0, 9), (0, 9), (1, 7), (2, 5))
    ):
        for col in range(start, start + width):
            land = ((col + step // 3) % 11, row - 1) in CONTINENTS
            stage.dot(22 + col, 6 + row, GREEN if land else 0x2060C0)
    for ring in range(step // 4 % 4):
        x = 34 + ring * 4
        stage.dots([(x, 8), (x + 1, 9), (x + 1, 10), (x, 11)], SKY)


def delegate(stage: Stage, step: int) -> None:
    """Little helpers hurry off with a parcel."""
    stage.clawd(0, 2, "caret")
    for i in range(3):
        x = 16 + (step + i * 13) % 39
        hop = (step // 2 + i) % 2
        stage.box(x, 10 - hop, 5, 3, ORANGE)
        stage.dots([(x + 1, 13 - hop), (x + 3, 13 - hop)], ORANGE)
        stage.dots([(x + 1, 11 - hop), (x + 3, 11 - hop)], 0)
        stage.box(x + 1, 8 - hop, 3, 2, BRICK)


FULL_SCREEN = frozenset({Activity.THINK})  # shown without the title and the minutes
SCENES: dict[Activity, Scene] = {
    Activity.THINK: think,
    Activity.READ: read,
    Activity.SEARCH: search,
    Activity.EDIT: edit,
    Activity.RUN: run,
    Activity.WEB: web,
    Activity.DELEGATE: delegate,
}
