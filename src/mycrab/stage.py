"""The 52x16 picture a scene draws on."""

from collections.abc import Sequence

from mycrab import clawd, font

WIDTH, HEIGHT = 52, 16
TEXT_X, TEXT_W = 18, 34  # the text area, right of Clawd

type Pixels = list[int]  # WIDTH * HEIGHT colors 0xRRGGBB, row by row


HAT, HAT_TRIM = 0xD02828, 0xF0F0F0


class Stage:
    def __init__(self, festive: bool = False) -> None:
        self.pixels: Pixels = [0] * (WIDTH * HEIGHT)
        self.festive = festive  # Christmas: a Santa hat, snow, presents

    def dot(self, x: int, y: int, color: int) -> None:
        if 0 <= x < WIDTH and 0 <= y < HEIGHT:
            self.pixels[y * WIDTH + x] = color

    def dots(self, points: Sequence[tuple[int, int]], color: int) -> None:
        for x, y in points:
            self.dot(x, y, color)

    def box(self, x: int, y: int, w: int, h: int, color: int) -> None:
        for row in range(y, y + h):
            for col in range(x, x + w):
                self.dot(col, row, color)

    def clawd(self, x: int, y: int, eyes: str = "open") -> None:
        for dy, row in enumerate(clawd.clawd(eyes=eyes)):
            for dx, ch in enumerate(row):
                if ch in clawd.PALETTE:
                    self.dot(x + dx, y + dy, clawd.PALETTE[ch])
        if self.festive:
            self.box(x + 3, y + 3, 10, 1, HAT_TRIM)
            self.box(x + 4, y + 2, 8, 1, HAT)
            self.box(x + 6, y + 1, 5, 1, HAT)
            self.box(x + 9, y, 3, 1, HAT)
            self.box(x + 12, y, 2, 2, HAT_TRIM)

    def mini_hat(self, x: int, y: int) -> None:
        """The hat of a small Clawd whose head is at y."""
        self.box(x + 1, y, 6, 1, HAT_TRIM)
        self.box(x + 2, y - 1, 4, 1, HAT)
        self.box(x + 4, y - 2, 2, 1, HAT)
        self.dot(x + 6, y - 2, HAT_TRIM)

    def glyph(self, x: int, y: int, rows: Sequence[str], color: int, scale: int = 1) -> None:
        for dy, row in enumerate(rows):
            for dx, ch in enumerate(row):
                if ch != ".":
                    self.box(x + dx * scale, y + dy * scale, scale, scale, color)

    def text(self, text: str, y: int, color: int) -> None:
        """Text in the text area, clipped to it."""
        for i, char in enumerate(text):
            for dy, row in enumerate(font.GLYPHS.get(char, ())):
                for dx, bit in enumerate(row):
                    x = font.GLYPH_STEP * i + dx
                    if bit == "#" and x < TEXT_W:
                        self.dot(TEXT_X + x, y + dy, color)

    def dim(self, factor: float) -> None:
        self.pixels = [
            sum(int((p >> bits & 255) * factor) << bits for bits in (16, 8, 0)) for p in self.pixels
        ]
