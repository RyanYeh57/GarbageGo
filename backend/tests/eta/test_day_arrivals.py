"""day_arrivals: actual / estimated / seen / none per stop on any day (docs/specs/2026-12-17-chat-day-schedule-design.md §4.2)."""
from datetime import date, datetime, time, timedelta

import pytest

from app.api.schemas import ArrivalSource
from app.core.clock import TAIPEI
from app.modules.eta.service import day_arrivals, day_relation, latest_gps_at

DAY = date(2026, 11, 2)  # Monday
EVENING = [(1, "general", time(19, 0), time(19, 0))]


def T(h, m, day=DAY):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TAIPEI)


def weeks(n, day=DAY):
    return day + timedelta(weeks=n)


LATER = T(12, 0, DAY + timedelta(days=3))  # a `now` after DAY has ended


@pytest.fixture
def stop(add_stop):
    return add_stop(1, dlat=0, slots=EVENING)


def one(session, stop_id, now, day=DAY):
    return day_arrivals(session, [stop_id], day, now)[stop_id]


def add_habit_history(add_arrival, stop_id):
    """4 Monday arrivals at 19:00 in weeks -1..-4; the week -1 one also had an early pass (habit stop)."""
    for n in range(1, 5):
        d = weeks(-n)
        add_arrival(stop_id, d, T(19, 0, d), early_pass_at=T(18, 40, d) if n == 1 else None)


def test_day_relation_uses_taipei_date():
    late = datetime(2026, 12, 8, 0, 30, tzinfo=TAIPEI)  # UTC is still 12-07
    assert day_relation(date(2026, 12, 8), late) == "today"
    assert day_relation(date(2026, 12, 7), late) == "past"
    assert day_relation(date(2026, 12, 9), late) == "future"


def test_past_record_is_actual(db_session, stop, add_arrival):
    add_arrival(stop, DAY, T(19, 5))
    r = one(db_session, stop, LATER)
    assert r.source == ArrivalSource.actual and r.arrived_at == T(19, 5)
    assert r.eta is None and r.seen_at is None


def test_actual_takes_earliest(db_session, stop, add_arrival):
    add_arrival(stop, DAY, T(19, 10), car="KED-0001")
    add_arrival(stop, DAY, T(19, 2), car="KED-0002")
    assert one(db_session, stop, LATER).arrived_at == T(19, 2)


def test_past_without_record_uses_history(db_session, stop, add_arrival):
    for n, minute in ((1, 0), (2, 10), (3, 20)):
        add_arrival(stop, weeks(-n), T(19, minute, weeks(-n)))
    r = one(db_session, stop, LATER)
    assert (r.source, r.eta, r.eta_low, r.eta_high, r.method) == (
        ArrivalSource.estimated, T(19, 10), T(19, 0), T(19, 20), "historical_avg")
    assert r.arrived_at is None


def test_past_without_history_uses_schedule(db_session, stop):
    r = one(db_session, stop, LATER)
    assert r.source == ArrivalSource.estimated and r.method == "schedule" and r.eta == T(19, 0)


def test_past_estimate_ignores_later_days(db_session, stop, add_arrival):
    for n in (1, 2, 3):
        add_arrival(stop, weeks(n), T(19, 30, weeks(n)))
    r = one(db_session, stop, T(12, 0, weeks(4)))
    assert r.source == ArrivalSource.estimated and r.method == "schedule"


def test_past_early_habit_record_is_seen(db_session, stop, add_arrival, add_ping):
    """A worker that stopped after an early pass leaves only that pass; it is not proof (review finding 1)."""
    add_habit_history(add_arrival, stop)
    add_arrival(stop, DAY, T(18, 44))
    add_ping("KED-0001", 0, T(18, 50))  # GPS ends before slot end + 45 min
    r = one(db_session, stop, LATER)
    assert r.source == ArrivalSource.seen and r.seen_at == T(18, 44) and r.arrived_at is None


def test_past_early_habit_record_with_full_gps_is_actual(db_session, stop, add_arrival, add_ping):
    """The truck's GPS ran past slot end + 45 min with no later pass: the early pass was the collection."""
    add_habit_history(add_arrival, stop)
    add_arrival(stop, DAY, T(18, 44))
    add_ping("KED-0001", 0.01, T(20, 30))
    r = one(db_session, stop, LATER)
    assert r.source == ArrivalSource.actual and r.arrived_at == T(18, 44)


def test_past_habit_record_near_slot_is_actual(db_session, stop, add_arrival):
    add_habit_history(add_arrival, stop)
    add_arrival(stop, DAY, T(18, 55))  # within habit_hold_min of the slot start
    assert one(db_session, stop, LATER).source == ArrivalSource.actual


def test_past_early_record_at_ordinary_stop_is_actual(db_session, stop, add_arrival):
    add_arrival(stop, DAY, T(18, 44))
    assert one(db_session, stop, LATER).source == ArrivalSource.actual


def test_today_early_habit_record_without_later_gps_is_seen(db_session, stop, add_arrival, add_ping):
    add_habit_history(add_arrival, stop)
    add_arrival(stop, DAY, T(18, 44), evidence_at=T(18, 46))
    add_ping("KED-0001", 0, T(18, 46))  # worker stopped here
    assert one(db_session, stop, T(20, 0)).source == ArrivalSource.seen


def test_today_early_habit_record_after_window_is_actual(db_session, stop, add_arrival, add_ping):
    """Same as estimate_many: once GPS has covered slot end + 45 min, the early pass counts."""
    add_habit_history(add_arrival, stop)
    add_arrival(stop, DAY, T(18, 44), evidence_at=T(18, 46))
    add_ping("KED-0001", 0.01, T(19, 50))
    assert one(db_session, stop, T(20, 0)).source == ArrivalSource.actual


def test_latest_gps_at_ignores_later_pings(db_session, add_ping):
    add_ping("KED-0001", 0, T(18, 30))
    add_ping("KED-0001", 0, T(18, 50))
    assert latest_gps_at(db_session, T(18, 40)) == T(18, 30)
    assert latest_gps_at(db_session, T(18, 0)) is None


def test_today_record_is_actual(db_session, stop, add_arrival):
    add_arrival(stop, DAY, T(19, 5), evidence_at=T(19, 6))
    r = one(db_session, stop, T(19, 30))
    assert r.source == ArrivalSource.actual and r.arrived_at == T(19, 5)


def test_today_future_evidence_is_none(db_session, stop, add_arrival):
    add_arrival(stop, DAY, T(19, 3), evidence_at=T(19, 10))
    r = one(db_session, stop, T(19, 5))
    assert r.source == ArrivalSource.none and r.arrived_at is None


def test_today_held_is_seen(db_session, stop, add_arrival):
    add_habit_history(add_arrival, stop)
    add_arrival(stop, DAY, T(18, 44), evidence_at=T(18, 46))
    r = one(db_session, stop, T(18, 50))
    assert r.source == ArrivalSource.seen and r.seen_at == T(18, 44) and r.arrived_at is None


def test_today_held_and_real_pass_is_actual(db_session, stop, add_arrival):
    add_habit_history(add_arrival, stop)
    add_arrival(stop, DAY, T(18, 44), evidence_at=T(18, 46), car="KED-0001")
    add_arrival(stop, DAY, T(19, 1), evidence_at=T(19, 2), car="KED-0002")
    r = one(db_session, stop, T(19, 5))
    assert r.source == ArrivalSource.actual and r.arrived_at == T(19, 1)


def test_today_never_estimated(db_session, stop, add_arrival):
    for n, minute in ((1, 0), (2, 10), (3, 20)):
        add_arrival(stop, weeks(-n), T(19, minute, weeks(-n)))
    r = one(db_session, stop, T(18, 0))
    assert r.source == ArrivalSource.none and r.eta is None and r.method is None


def test_future_is_estimated_from_history_before_today(db_session, stop, add_arrival):
    for n, minute in ((1, 0), (2, 10), (3, 20)):
        add_arrival(stop, weeks(-n), T(19, minute, weeks(-n)))
    future = weeks(1)
    r = one(db_session, stop, T(12, 0), day=future)
    assert (r.source, r.eta, r.method) == (ArrivalSource.estimated, T(19, 10, future), "historical_avg")


def test_future_ignores_records_on_that_day(db_session, stop, add_arrival):
    add_arrival(stop, weeks(1), T(19, 5, weeks(1)))  # cannot exist in reality; must not count
    r = one(db_session, stop, T(12, 0), day=weeks(1))
    assert r.source == ArrivalSource.estimated


def test_stop_without_slot_that_day_is_left_out(db_session, add_stop):
    sid = add_stop(1, slots=[(2, "general", time(19, 0), time(19, 0))])
    assert day_arrivals(db_session, [sid], DAY, LATER) == {}


def test_holiday_is_empty(db_session, add_stop):
    holiday = date(2026, 10, 10)  # Saturday
    sid = add_stop(1, slots=[(6, "general", time(19, 0), time(19, 0))])
    assert day_arrivals(db_session, [sid], holiday, LATER) == {}
