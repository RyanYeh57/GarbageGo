from datetime import date, datetime, time, timedelta

import pytest

from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.modules.eta.baseline import Baseline, habit_stops, historical_baselines, schedule_baseline

DAY = date(2026, 11, 2)  # Monday
EVENING = [(1, "general", time(19, 0), time(19, 0))]


def T(h, m, day=DAY):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TAIPEI)


def weeks_ago(n):
    return DAY - timedelta(weeks=n)


@pytest.fixture
def stop(add_stop):
    return add_stop(1, dlat=0, slots=EVENING)


def test_schedule_baseline_widens_point_slot():
    s = get_settings()
    b = schedule_baseline(DAY, time(19, 0), time(19, 0))
    assert b == Baseline(
        eta=T(19, 0),
        low=T(19, 0) + timedelta(minutes=s.schedule_offset_low_min),
        high=T(19, 0) + timedelta(minutes=s.schedule_offset_high_min),
        method="schedule",
    )


def test_schedule_baseline_eta_is_slot_midpoint():
    s = get_settings()
    b = schedule_baseline(DAY, time(19, 0), time(19, 30))
    assert b.eta == T(19, 15)
    assert b.low == T(19, 0) + timedelta(minutes=s.schedule_offset_low_min)
    assert b.high == T(19, 30) + timedelta(minutes=s.schedule_offset_high_min)


def test_history_needs_three_records(db_session, stop, add_arrival):
    for n in (1, 2):
        add_arrival(stop, weeks_ago(n), T(19, 0, weeks_ago(n)))
    assert historical_baselines(db_session, [stop], DAY, DAY) == {}
    add_arrival(stop, weeks_ago(3), T(19, 0, weeks_ago(3)))
    assert stop in historical_baselines(db_session, [stop], DAY, DAY)


def test_history_mean_min_max(db_session, stop, add_arrival):
    for n, minute in ((1, 0), (2, 10), (3, 20)):
        add_arrival(stop, weeks_ago(n), T(19, minute, weeks_ago(n)))
    assert historical_baselines(db_session, [stop], DAY, DAY)[stop] == Baseline(
        eta=T(19, 10), low=T(19, 0), high=T(19, 20), method="historical_avg")


def test_history_ignores_other_weekdays_and_future(db_session, stop, add_arrival):
    for n in (1, 2):
        add_arrival(stop, weeks_ago(n), T(19, 0, weeks_ago(n)))
    tuesday = weeks_ago(1) + timedelta(days=1)
    add_arrival(stop, tuesday, T(19, 0, tuesday))
    add_arrival(stop, DAY, T(19, 0))  # service_date == before -> not history yet
    assert historical_baselines(db_session, [stop], DAY, DAY) == {}


def test_history_only_last_8_weeks(db_session, stop, add_arrival):
    for n in (1, 2, 9):
        add_arrival(stop, weeks_ago(n), T(19, 0, weeks_ago(n)))
    assert historical_baselines(db_session, [stop], DAY, DAY) == {}


def test_history_uses_before_not_day(db_session, stop, add_arrival):
    # evaluation asks about DAY but only allows history before an earlier cut-off
    for n in (1, 2, 3):
        add_arrival(stop, weeks_ago(n), T(19, 0, weeks_ago(n)))
    assert historical_baselines(db_session, [stop], DAY, weeks_ago(2)) == {}


def test_history_across_midnight(db_session, stop, add_arrival):
    # 23:50 on the service date, 00:10 and 00:00 on the next calendar day -> mean 00:00 of DAY + 1
    for n, (h, m, next_day) in ((1, (23, 50, False)), (2, (0, 10, True)), (3, (0, 0, True))):
        service = weeks_ago(n)
        add_arrival(stop, service, T(h, m, service + timedelta(days=next_day)))
    b = historical_baselines(db_session, [stop], DAY, DAY)[stop]
    nxt = DAY + timedelta(days=1)
    assert (b.eta, b.low, b.high) == (T(0, 0, nxt), T(23, 50), T(0, 10, nxt))


def test_history_only_for_requested_stops(db_session, add_stop, add_arrival):
    a = add_stop(1, dlat=0, slots=EVENING)
    b = add_stop(2, slots=EVENING)
    for n in (1, 2, 3):
        add_arrival(a, weeks_ago(n), T(19, 0, weeks_ago(n)))
        add_arrival(b, weeks_ago(n), T(19, 0, weeks_ago(n)))
    assert set(historical_baselines(db_session, [a], DAY, DAY)) == {a}


@pytest.fixture
def rec(add_arrival):
    def _rec(stop_id, n, early, on=None):
        day = on or weeks_ago(n)
        add_arrival(stop_id, day, T(19, 0, day), early_pass_at=T(18, 40, day) if early else None)
    return _rec


def test_habit_needs_min_records(db_session, stop, rec):
    for n in (1, 2, 3):
        rec(stop, n, True)
    assert habit_stops(db_session, [stop], DAY) == set()
    rec(stop, 4, False)
    assert habit_stops(db_session, [stop], DAY) == {stop}  # 3/4 early


@pytest.mark.parametrize("total, expected", [(4, True), (5, False)])
def test_habit_rate_threshold(db_session, stop, rec, total, expected):
    rec(stop, 1, True)
    for n in range(2, total + 1):
        rec(stop, n, False)
    assert habit_stops(db_session, [stop], DAY) == ({stop} if expected else set())


def test_habit_counts_all_weekdays(db_session, stop, rec):
    for i in range(4):  # Monday .. Thursday of one week
        rec(stop, 1, i == 0, on=weeks_ago(1) + timedelta(days=i))
    assert habit_stops(db_session, [stop], DAY) == {stop}


def test_habit_window_lower_bound(db_session, stop, rec):
    for n in (1, 2, 3):
        rec(stop, n, n == 1)
    rec(stop, 9, False)  # older than history_weeks -> not counted; if it were, 4 records with 1 early
    assert habit_stops(db_session, [stop], DAY) == set()


def test_habit_window_uses_before(db_session, stop, rec):
    for n in (1, 2, 3, 4):
        rec(stop, n, n == 1)
    assert habit_stops(db_session, [stop], DAY) == {stop}
    assert habit_stops(db_session, [stop], weeks_ago(2)) == set()  # only weeks 3 and 4 are before the cut-off


def test_habit_excludes_before_date_itself(db_session, stop, rec):
    for n in (1, 2, 3):
        rec(stop, n, n == 1)
    rec(stop, 0, False, on=DAY)  # service_date == before -> not history yet
    assert habit_stops(db_session, [stop], DAY) == set()


def test_habit_empty_ids(db_session):
    assert habit_stops(db_session, [], DAY) == set()
