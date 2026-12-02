"""Decides which picture the clock gets at a given time. No threads, no sleeping."""

import logging
import random
from dataclasses import replace

from mycrab import scenes
from mycrab.clock import Clock
from mycrab.sessions import Activity, Page, SessionList, SessionPage, pages
from mycrab.stage import Pixels
from mycrab.thinking import STORY_STEPS

REPEAT_S = 6  # an unchanged picture is sent again, in case another program removed the app
MAX_HELD = 32
HOLD_S = 3.0  # an activity stays at least this long, so a short one can be seen

log = logging.getLogger(__name__)


class Player:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._index = 0
        self._page_start = 0.0
        self._alerted: frozenset[tuple[str, int]] = frozenset()
        self._held: dict[str, tuple[Activity, float, int]] = {}  # shown, since, first step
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

        page = self._hold(page, monotonic)
        pixels = scenes.draw(page, int((monotonic - self._page_start) / scenes.TICK_S))
        stale = monotonic - self._last_sent >= REPEAT_S
        if pixels != self._last_pixels or alert or stale:
            self._clock.show(pixels, REPEAT_S)
            self._last_pixels, self._last_sent = pixels, monotonic
        if alert:
            self._clock.bring_to_front()
            self._alerted = requests
            log.info("alert: moved to the front")

    def _hold(self, page: Page, monotonic: float) -> Page:
        """The page with the activity to show: the one before, until its time is over."""
        if not isinstance(page, SessionPage):
            return page
        session_id = page.session.id
        shown, since, first = self._held.get(session_id, (Activity.OTHER, 0.0, 0))
        # the hammer is the fallback and needs no minimum time
        may_change = shown is Activity.OTHER or monotonic - since >= HOLD_S
        if may_change and shown is not page.activity:
            shown, since = page.activity, monotonic
            first = random.choice((0, STORY_STEPS)) if shown is Activity.THINK else 0
            self._held[session_id] = (shown, since, first)
            self._held = dict(list(self._held.items())[-MAX_HELD:])
        step = first + int((monotonic - since) / scenes.TICK_S)
        return replace(page, activity=shown, activity_step=step)

    def _start_page(self, index: int, monotonic: float) -> None:
        self._index, self._page_start = index, monotonic
