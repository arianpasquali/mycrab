"""The sessions the mod reports: parsing (a trust boundary) and what to show for them."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum

MAX_SESSIONS = 5
MAX_ACTIVITIES = 32  # oldest reports are dropped beyond this
MAX_ID = 64
IDLE_AFTER_S = 300  # a session done for longer than this is idle
PARTY_S = 30  # Clawd celebrates only this long after a session is done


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


class Activity(StrEnum):
    THINK = "think"
    READ = "read"
    SEARCH = "search"
    EDIT = "edit"
    RUN = "run"
    WEB = "web"
    DELEGATE = "delegate"
    OTHER = "other"


class MalformedError(ValueError):
    """The request does not match docs/data-interface.md."""


@dataclass(frozen=True)
class Session:
    id: str
    state: State
    since: int
    title: str

    def age(self, now: float) -> float:
        return max(0.0, now - self.since)

    def state_at(self, now: float) -> State:
        idle = self.state is State.DONE and self.age(now) > IDLE_AFTER_S
        return State.IDLE if idle else self.state


@dataclass(frozen=True)
class SessionList:
    seq: int = 0
    valid_until: int = 0
    sessions: tuple[Session, ...] = ()
    activities: Mapping[str, tuple[int, Activity]] = field(default_factory=dict)  # id: (at, kind)

    def current(self, now: float) -> tuple[Session, ...]:
        return self.sessions if self.valid_until > now else ()

    def open_requests(self, now: float) -> frozenset[tuple[str, int]]:
        """One key per request that waits for the person; a new request has a new key."""
        return frozenset((s.id, s.since) for s in self.current(now) if s.state.needs_you)

    def updated(self, body: object) -> "SessionList":
        """The list after a request body. A list older than this one changes nothing."""
        if not isinstance(body, dict):
            raise MalformedError("body must be an object")
        result = self
        if "sessions" in body:
            new = parse_sessions(body["sessions"])
            if new.seq >= self.seq:
                result = replace(new, activities=self.activities)
        if "activity" in body:
            result = result._with_activity(body["activity"])
        return result

    def _with_activity(self, value: object) -> "SessionList":
        if not isinstance(value, dict):
            raise MalformedError("activity must be an object")
        session_id = value.get("id")
        if not isinstance(session_id, str) or len(session_id) > MAX_ID:
            raise MalformedError("id must be short text")
        try:
            kind = Activity(str(value.get("kind")))
        except ValueError as error:
            raise MalformedError("unknown activity") from error
        at = _whole(value.get("at"), "at")
        if session_id in self.activities and self.activities[session_id][0] > at:
            return self
        known = sorted({**self.activities, session_id: (at, kind)}.items(), key=lambda i: i[1][0])
        return replace(self, activities=dict(known[-MAX_ACTIVITIES:]))


@dataclass(frozen=True)
class SessionPage:
    session: Session
    state: State
    minutes: int
    party: bool
    activity: Activity = Activity.OTHER
    activity_step: int = 0


@dataclass(frozen=True)
class OverviewPage:
    states: tuple[State, ...]


@dataclass(frozen=True)
class NightPage:
    """No session is reporting."""


type Page = SessionPage | OverviewPage | NightPage


def pages(sessions: SessionList, now: float) -> list[Page]:
    """The pages to show now, never empty: waiting sessions, the overview, the others."""
    live = sessions.current(now)
    if not live:
        return [NightPage()]
    session_pages = [
        SessionPage(
            s,
            s.state_at(now),
            int(s.age(now)) // 60,
            s.age(now) <= PARTY_S,
            sessions.activities.get(s.id, (0, Activity.OTHER))[1],
        )
        for s in live
    ]
    urgent: list[Page] = [p for p in session_pages if p.state.needs_you]
    others: list[Page] = [p for p in session_pages if not p.state.needs_you]
    overview = [OverviewPage(tuple(p.state for p in session_pages))] if len(live) > 1 else []
    return [*urgent, *overview, *others]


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
    title = entry.get("title") or f"Claude {entry.get('nr', '')}"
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
