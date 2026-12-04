"""Decides which picture the clock gets at a given time. No threads, no sleeping."""

import logging
from datetime import date

from mycrab import scenes
from mycrab.clock import Clock
from mycrab.sessions import SessionList, pages
from mycrab.stage import Pixels

REPEAT_S = 6  # an unchanged picture is sent again, in case another program removed the app

log = logging.getLogger(__name__)


class Player:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._index = 0
        self._page_start = 0.0
        self._alerted: frozenset[tuple[str, int]] = frozenset()
        self._last_pixels: Pixels | None = None
        self._last_sent = 0.0

    def tick(self, sessions: SessionList, now: float, monotonic: float) -> None:
        """Sends what the clock lacks. Raises ClockError; the next tick then tries again."""
        requests = sessions.open_requests(now)
        self._alerted &= requests
        alert = bool(requests - self._alerted)
        current = pages(sessions, now)
        page = current[self._index % len(current)]
        if alert:
            self._start_page(0, monotonic)
        elif monotonic - self._page_start >= scenes.page_steps(page) * scenes.TICK_S:
            self._start_page(self._index + 1, monotonic)
        page = current[self._index % len(current)]

        step = int((monotonic - self._page_start) / scenes.TICK_S)
        pixels = scenes.draw(page, step, scenes.festive(date.fromtimestamp(now)))
        stale = monotonic - self._last_sent >= REPEAT_S
        if pixels != self._last_pixels or alert or stale:
            self._clock.show(pixels, REPEAT_S)
            self._last_pixels, self._last_sent = pixels, monotonic
        if alert:
            self._clock.bring_to_front()
            self._alerted = requests
            log.info("alert: moved to the front")

    def _start_page(self, index: int, monotonic: float) -> None:
        self._index, self._page_start = index, monotonic
