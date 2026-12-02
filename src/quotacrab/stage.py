"""The 52x16 picture a scene draws on."""

from collections.abc import Sequence

from quotacrab import clawd, font

WIDTH, HEIGHT = 52, 16
TEXT_X, TEXT_W = 18, 34  # the text area, right of Clawd

type Pixels = list[int]  # WIDTH * HEIGHT colors 0xRRGGBB, row by row


class Stage:
    def __init__(self) -> None:
        self.pixels: Pixels = [0] * (WIDTH * HEIGHT)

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

    def glyph(self, x: int, y: int, rows: Sequence[str], color: int, scale: int = 1) -> None:
        for dy, row in enumerate(rows):
            for dx, ch in enumerate(row):
                if ch != ".":
                    self.box(x + dx * scale, y + dy * scale, scale, scale, color)

    def text(self, text: str, y: int, color: int, shift: int = 0) -> None:
        """Text in the text area, moved left by `shift` pixels and clipped to the area."""
        for i, char in enumerate(text):
            for dy, row in enumerate(font.GLYPHS.get(char, ())):
                for dx, bit in enumerate(row):
                    x = font.GLYPH_STEP * i + dx - shift
                    if bit == "#" and 0 <= x < TEXT_W:
                        self.dot(TEXT_X + x, y + dy, color)

    def dim(self, factor: float) -> None:
        self.pixels = [
            sum(int((p >> bits & 255) * factor) << bits for bits in (16, 8, 0)) for p in self.pixels
        ]
