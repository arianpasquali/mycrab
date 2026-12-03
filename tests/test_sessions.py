from typing import Any

import pytest

from mycrab.sessions import (
    WEEK_EVERY_S,
    WEEK_SHOWN_S,
    MalformedError,
    NightPage,
    OverviewPage,
    SessionList,
    SessionPage,
    State,
    WeekPage,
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


def test_waiting_session_first_then_only_the_overview() -> None:
    work, wait, overview = (
        entry("work", age=750, title="Fix login page", project="secret"),
        entry("wait", nr=2, project="secret"),
        OverviewPage((State.WORK, State.WAIT)),
    )
    first, second = pages(taken(work, wait), NOW)
    assert isinstance(first, SessionPage)
    assert (first.state, first.session.title) == (State.WAIT, "")  # never the folder or a number
    assert second == overview


@pytest.mark.parametrize(("age", "state"), [(10, State.DONE), (300, State.DONE), (400, State.IDLE)])
def test_done_becomes_idle(age: int, state: State) -> None:
    (page,) = pages(taken(entry("done", age=age)), NOW)
    assert isinstance(page, SessionPage)
    assert page.state == state


def minutes(*steps: tuple[str, int], now: int) -> int:
    """The wall's minutes after states that each began at a minute."""
    sessions = SessionList()
    for seq, (state, minute) in enumerate(steps):
        item = {"id": "abc123", "state": state, "since": NOW + 60 * minute}
        sessions = sessions.updated(body(item, seq=seq, valid=99_999))
    (page,) = pages(sessions, NOW + 60 * now)
    assert isinstance(page, SessionPage)
    return int(page.worked) // 60


def test_the_wall_keeps_growing_after_a_request_but_waiting_does_not_count() -> None:
    assert minutes(("work", 0), ("wait", 5), ("work", 15), now=18) == 8
    assert (
        minutes(
            ("work", 0), ("wait", 5), ("ask", 6), ("work", 9), ("wait", 11), ("work", 20), now=21
        )
        == 8
    )
    assert minutes(("work", 0), ("wait", 5), ("work", 15), ("work", 15), now=18) == 8  # sent again


def test_a_new_turn_starts_a_new_wall() -> None:
    assert minutes(("work", 0), ("done", 5), ("work", 6), now=8) == 2
    assert minutes(("work", 0), ("wait", 5), ("fail", 6), ("work", 7), now=8) == 1
    assert minutes(("done", 0), ("wait", 5), ("work", 7), now=8) == 1
    assert minutes(("work", 0), ("work", 4), now=8) == 4


def test_a_new_request_has_a_new_key_until_it_expires() -> None:
    asked = taken(entry("ask", age=5))
    assert asked.open_requests(NOW) == {("abc123", NOW - 5)}
    assert asked.open_requests(NOW + 61) == frozenset()
    assert taken(entry("work")).open_requests(NOW) == frozenset()


def test_an_older_list_changes_nothing() -> None:
    newer = SessionList().updated(body(entry("ask"), seq=5))
    assert newer.updated(body(seq=4)) == newer
    assert newer.updated(body(seq=4) | limits()).week is not None


def limits(**window: object) -> dict[str, Any]:
    week = {"pct": 26, "resetsAt": NOW + 2 * 86_400, **window}
    return {"limits": {"v": 1, "validUntil": NOW + 1500, "windows": {"seven_day": week}}}


def test_the_week_shows_now_and_then_when_all_sessions_are_idle() -> None:
    turn = NOW - NOW % WEEK_EVERY_S + WEEK_EVERY_S
    idle = {"id": "abc123", "state": "done", "since": turn - 400}
    for items in ([idle], [idle, idle, idle]):
        sessions = SessionList().updated(body(*items, valid=9999) | limits())
        for at in (turn, turn + WEEK_SHOWN_S - 1, turn + WEEK_EVERY_S):
            (shown,) = pages(sessions, at)
            assert isinstance(shown, WeekPage)
            assert shown.used == 26
        for at in (turn - 1, turn + WEEK_SHOWN_S, turn + WEEK_EVERY_S - 1):
            assert not any(isinstance(p, WeekPage) for p in pages(sessions, at))
    for state in ("work", "wait", "ask", "fail", "done"):
        other = {"id": "def456", "state": state, "since": turn}
        mixed = SessionList().updated(body(other, idle, valid=9999) | limits())
        assert not any(isinstance(p, WeekPage) for p in pages(mixed, turn))


def test_the_week_hides_after_its_reset_and_when_it_is_old() -> None:
    idle = SessionList().updated(body(entry("done", age=400), valid=9999))
    for sessions, age in (
        (idle.updated(limits(resetsAt=NOW + 10)), 11),
        (idle.updated(limits()), 1800),  # the week's turn,
    ):
        (shown,) = pages(sessions, NOW + age)
        assert isinstance(shown, SessionPage)
        assert shown.state is State.IDLE
    assert SessionList().updated(limits(resetsAt=None)).week is None


def test_without_sessions_the_last_week_stays_until_its_reset() -> None:
    sessions = SessionList().updated(limits())
    for age in (0, 86_400):  # also when the value is old: no session can bring a newer one
        (shown,) = pages(sessions, NOW + age)
        assert isinstance(shown, WeekPage)
        assert shown.asleep
    assert pages(sessions, NOW + 2 * 86_400) == [NightPage()]


def test_a_list_without_limits_keeps_the_week() -> None:
    assert SessionList().updated(limits()).updated(body(entry())).week is not None


@pytest.mark.parametrize(
    "bad",
    [
        {"limits": {}},
        {"limits": {"windows": {"seven_day": 5}}},
        limits(pct="26"),
        limits(pct=True),
        limits(pct=-1),
        limits(pct=float("nan")),
        limits(pct=float("inf")),
        limits(resetsAt="soon"),
        limits(resetsAt=10**400),
    ],
)
def test_malformed_limits_are_rejected(bad: object) -> None:
    with pytest.raises(MalformedError):
        SessionList().updated(bad)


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
        {"sessions": {**body()["sessions"], "seq": True}},
    ],
)
def test_malformed_bodies_are_rejected(bad: object) -> None:
    with pytest.raises(MalformedError):
        SessionList().updated(bad)
