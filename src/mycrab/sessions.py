"""The sessions the mod reports: parsing (a trust boundary) and what to show for them."""

import re
from dataclasses import dataclass, replace
from enum import StrEnum

MAX_SESSIONS = 5
IDLE_AFTER_S = 300  # a session done for longer than this is idle
WEEK_S = 7 * 24 * 3600
MAX_TIME = 2**40  # later times are not real


class State(StrEnum):
    WAIT = "wait"
    ASK = "ask"
    WORK = "work"
    FAIL = "fail"
    DONE = "done"
    IDLE = "idle"  # never sent by the mod: a session that has been done for a while

    @property
    def needs_you(self) -> bool:
        return self in (State.WAIT, State.ASK)


class MalformedError(ValueError):
    """The request does not match docs/data-interface.md."""


@dataclass(frozen=True)
class Session:
    id: str
    state: State
    since: int
    title: str
    worked: int = 0  # seconds of work in this turn before `since`

    def age(self, now: float) -> float:
        return max(0.0, now - self.since)

    def after(self, before: "Session | None") -> "Session":
        """This session with the work it did before it had to wait for the person."""
        if before is None:
            return self
        if (self.state, self.since) == (before.state, before.since):
            return replace(self, worked=before.worked)
        resumes = self.state is State.WORK and before.state.needs_you
        if not (resumes or self.state.needs_you):
            return self  # a new turn, or the end of one
        if before.state is not State.WORK and not before.state.needs_you:
            return self  # the turn's work was not seen
        more = max(0, self.since - before.since) if before.state is State.WORK else 0
        return replace(self, worked=before.worked + more)

    def state_at(self, now: float) -> State:
        idle = self.state is State.DONE and self.age(now) > IDLE_AFTER_S
        return State.IDLE if idle else self.state


@dataclass(frozen=True)
class Week:
    """How much of the weekly limit is used."""

    used: float  # percent, can go above 100
    resets_at: int
    valid_until: int

    def current(self, now: float) -> bool:
        return now < min(self.resets_at, self.valid_until)

    def passed(self, now: float) -> float:
        """The part of the week that has passed, from 0 to 1."""
        return min(1.0, max(0.0, 1 - (self.resets_at - now) / WEEK_S))


@dataclass(frozen=True)
class SessionList:
    seq: int = 0
    valid_until: int = 0
    sessions: tuple[Session, ...] = ()
    week: Week | None = None

    def current(self, now: float) -> tuple[Session, ...]:
        return self.sessions if self.valid_until > now else ()

    def open_requests(self, now: float) -> frozenset[tuple[str, int]]:
        """One key per request that waits for the person; a new request has a new key."""
        return frozenset((s.id, s.since) for s in self.current(now) if s.state.needs_you)

    def updated(self, body: object) -> "SessionList":
        """The list after a request body. A list older than this one changes nothing."""
        if not isinstance(body, dict):
            raise MalformedError("body must be an object")
        week = parse_week(body["limits"]) if "limits" in body else self.week
        if "sessions" not in body:
            return replace(self, week=week)
        new = parse_sessions(body["sessions"])
        if new.seq < self.seq:
            return replace(self, week=week)
        known = {s.id: s for s in self.sessions}
        carried = tuple(s.after(known.get(s.id)) for s in new.sessions)
        return replace(new, sessions=carried, week=week)


@dataclass(frozen=True)
class SessionPage:
    session: Session
    state: State
    worked: float  # seconds in this turn


@dataclass(frozen=True)
class OverviewPage:
    states: tuple[State, ...]


@dataclass(frozen=True)
class NightPage:
    """No session is reporting."""


@dataclass(frozen=True)
class WeekPage:
    used: float  # percent
    passed: float  # the part of the week, from 0 to 1
    asleep: bool = False  # no session is reporting


type Page = SessionPage | OverviewPage | NightPage | WeekPage


def pages(sessions: SessionList, now: float) -> list[Page]:
    """The pages to show now, never empty: waiting sessions, the overview, the others, the week.

    The week, when known, stands in for all idle sessions.
    """
    live = sessions.current(now)
    week = sessions.week
    if not live:
        # without a session no newer value comes, so the last one stays until the reset
        if week is None or now >= week.resets_at:
            return [NightPage()]
        return [WeekPage(week.used, week.passed(now), asleep=True)]
    session_pages = [SessionPage(s, s.state_at(now), s.worked + s.age(now)) for s in live]
    states = tuple(p.state for p in session_pages)
    urgent: list[Page] = [p for p in session_pages if p.state.needs_you]
    others: list[Page] = [p for p in session_pages if not p.state.needs_you]
    overview = [OverviewPage(states)] if len(live) > 1 else []
    if week is None or State.IDLE not in states or not week.current(now):
        return [*urgent, *overview, *others]
    week_page = WeekPage(week.used, week.passed(now))
    if set(states) == {State.IDLE}:
        return [week_page]
    active = [p for p in others if not (isinstance(p, SessionPage) and p.state is State.IDLE)]
    return [*urgent, *overview, *active, week_page]


def parse_week(value: object) -> Week | None:
    """The weekly limit, if the request has one with a reset time."""
    if not isinstance(value, dict) or not isinstance(value.get("windows"), dict):
        raise MalformedError("limits must have windows")
    window = value["windows"].get("seven_day")
    if window is None:
        return None
    if not isinstance(window, dict):
        raise MalformedError("window must be an object")
    used = window.get("pct")
    if not isinstance(used, int | float) or isinstance(used, bool) or not 0 <= used <= 1000:
        raise MalformedError("pct must be a percentage")
    if window.get("resetsAt") is None:
        return None
    resets_at = _whole(window["resetsAt"], "resetsAt")
    if abs(resets_at) > MAX_TIME:
        raise MalformedError("resetsAt is not a time")
    return Week(float(used), resets_at, _whole(value.get("validUntil"), "validUntil"))


def parse_sessions(value: object) -> SessionList:
    if not isinstance(value, dict):
        raise MalformedError("sessions must be an object")
    entries = value.get("list")
    if not isinstance(entries, list):
        raise MalformedError("list must be an array")
    return SessionList(
        seq=_whole(value.get("seq"), "seq"),
        valid_until=_whole(value.get("validUntil"), "validUntil"),
        sessions=tuple(_parse_session(e) for e in entries[:MAX_SESSIONS]),
    )


def _parse_session(entry: object) -> Session:
    if not isinstance(entry, dict):
        raise MalformedError("entry must be an object")
    try:
        state = State(str(entry.get("state")))
    except ValueError as error:
        raise MalformedError("unknown state") from error
    if state is State.IDLE:
        raise MalformedError("unknown state")
    session_id = entry.get("id")
    if not isinstance(session_id, str):
        raise MalformedError("id must be text")
    title = entry.get("title") or ""
    if not isinstance(title, str):
        raise MalformedError("title must be text")
    return Session(session_id, state, _whole(entry.get("since"), "since"), _label(title))


def _whole(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise MalformedError(f"{name} must be a whole number")
    return value


def _label(text: str) -> str:
    """The text as the font can show it: printable ASCII in capital letters."""
    return re.sub(r"[^ -~]", "", text).upper().strip()
