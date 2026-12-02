from typing import Any

import pytest

from mycrab.sessions import (
    MAX_ACTIVITIES,
    Activity,
    MalformedError,
    NightPage,
    OverviewPage,
    SessionList,
    SessionPage,
    State,
    pages,
)

NOW = 1_800_000_000


def entry(state: str = "work", age: int = 0, **extra: object) -> dict[str, Any]:
    return {"id": "abc123", "state": state, "since": NOW - age, **extra}


def body(*entries: object, seq: int = 1, valid: int = 60) -> dict[str, Any]:
    return {"sessions": {"v": 1, "seq": seq, "validUntil": NOW + valid, "list": list(entries)}}


def taken(*entries: object) -> SessionList:
    return SessionList().updated(body(*entries))


def test_no_or_expired_sessions_show_the_night_page() -> None:
    assert pages(SessionList(), NOW) == [NightPage()]
    assert pages(taken(entry()), NOW + 61) == [NightPage()]


def test_waiting_session_first_then_overview_then_the_others() -> None:
    work, wait, overview = (
        entry("work", age=750, title="Fix login page", project="secret"),
        entry("wait", nr=2, project="secret"),
        OverviewPage((State.WORK, State.WAIT)),
    )
    first, second, third = pages(taken(work, wait), NOW)
    assert isinstance(first, SessionPage)
    assert isinstance(third, SessionPage)
    assert (first.state, first.session.title) == (State.WAIT, "CLAUDE 2")  # never the folder
    assert second == overview
    assert (third.session.title, third.minutes) == ("FIX LOGIN PAGE", 12)


@pytest.mark.parametrize(
    ("age", "state", "party"),
    [(10, State.DONE, True), (100, State.DONE, False), (400, State.IDLE, False)],
)
def test_done_celebrates_then_rests_then_is_idle(age: int, state: State, party: bool) -> None:
    (page,) = pages(taken(entry("done", age=age)), NOW)
    assert isinstance(page, SessionPage)
    assert (page.state, page.party) == (state, party)


def test_a_new_request_has_a_new_key_until_it_expires() -> None:
    asked = taken(entry("ask", age=5))
    assert asked.open_requests(NOW) == {("abc123", NOW - 5)}
    assert asked.open_requests(NOW + 61) == frozenset()
    assert taken(entry("work")).open_requests(NOW) == frozenset()


def test_an_older_list_changes_nothing() -> None:
    newer = SessionList().updated(body(entry("ask"), seq=5))
    assert newer.updated(body(seq=4)) is newer
    assert newer.updated({"limits": {}}) is newer


def activity(
    kind: object = "read", at: object = 1, session_id: object = "abc123"
) -> dict[str, Any]:
    return {"activity": {"id": session_id, "kind": kind, "at": at}}


def shown_activity(sessions: SessionList) -> Activity:
    (page,) = pages(sessions, NOW)
    assert isinstance(page, SessionPage)
    return page.activity


def test_activity_survives_a_new_list_and_ignores_older_reports() -> None:
    sessions = taken(entry()).updated(activity("read", 5)).updated(body(entry(), seq=2))
    assert shown_activity(sessions) is Activity.READ
    assert shown_activity(sessions.updated(activity("think", 4))) is Activity.READ
    assert shown_activity(sessions.updated(activity("think", 6))) is Activity.THINK
    assert shown_activity(taken(entry())) is Activity.OTHER


def test_activities_are_bounded() -> None:
    sessions = SessionList()
    for n in range(100):
        sessions = sessions.updated(activity(at=n, session_id=str(n)))
    assert list(sessions.activities) == [str(n) for n in range(100 - MAX_ACTIVITIES, 100)]


def test_at_most_five_sessions() -> None:
    assert len(taken(*[entry()] * 8).sessions) == 5


@pytest.mark.parametrize(
    "bad",
    [
        [],
        {"sessions": None},
        {"sessions": {}},
        body("text"),
        body(entry("idle")),  # the mod never sends it
        body(entry("dance")),
        body({**entry(), "since": "yesterday"}),
        body({**entry(), "since": float("inf")}),
        body({**entry(), "id": ["a"]}),
        body({**entry(), "title": 5}),
        {"activity": "read"},
        activity("dance"),
        activity(at="now"),
        activity(session_id="x" * 65),
        activity(session_id=5),
        {"sessions": {**body()["sessions"], "seq": True}},
    ],
)
def test_malformed_bodies_are_rejected(bad: object) -> None:
    with pytest.raises(MalformedError):
        SessionList().updated(bad)
