from datetime import date, datetime, time, timedelta

import pytest

from app.api.schemas import EtaStatus
from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.modules.eta.service import estimate, estimate_many

DAY = date(2026, 11, 2)  # Monday
CAR = "KED-0001"
EVENING = [(1, "general", time(19, 0), time(19, 0))]


def T(h, m, day=DAY):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TAIPEI)


def weeks_ago(n):
    return DAY - timedelta(weeks=n)


def offsets():
    s = get_settings()
    return timedelta(minutes=s.schedule_offset_low_min), timedelta(minutes=s.schedule_offset_high_min)


@pytest.fixture
def stop(add_stop):
    return add_stop(1, dlat=0, slots=EVENING)


@pytest.fixture
def with_history(stop, add_arrival):
    for n, minute in ((1, 0), (2, 10), (3, 20)):
        add_arrival(stop, weeks_ago(n), T(19, minute, weeks_ago(n)))
    return stop


def test_no_general_slot_today_is_no_data(db_session, add_stop):
    sid = add_stop(1, slots=[(2, "general", time(19, 0), time(19, 0)), (1, "recycle", time(19, 0), time(19, 0))])
    e = estimate(db_session, sid, T(18, 0))
    assert e.status == EtaStatus.no_data
    assert e.eta is None and e.scheduled_start is None and e.scheduled_end is None


def test_holiday_is_no_data(db_session, add_stop):
    holiday = date(2026, 10, 10)  # Saturday
    sid = add_stop(1, slots=[(6, "general", time(19, 0), time(19, 0))])
    assert estimate(db_session, sid, T(18, 0, holiday)).status == EtaStatus.no_data


def test_schedule_only(db_session, stop):
    low, high = offsets()
    e = estimate(db_session, stop, T(18, 0))
    assert e.status == EtaStatus.schedule_only
    assert (e.eta, e.eta_low, e.eta_high) == (T(19, 0), T(19, 0) + low, T(19, 0) + high)
    assert e.method == "schedule"
    assert (e.scheduled_start, e.scheduled_end) == (T(19, 0), T(19, 0))
    assert e.data_time is None


def test_historical(db_session, with_history):
    e = estimate(db_session, with_history, T(18, 0))
    assert e.status == EtaStatus.historical
    assert (e.eta, e.eta_low, e.eta_high, e.method) == (T(19, 10), T(19, 0), T(19, 20), "historical_avg")


def test_use_history_false_forces_schedule(db_session, with_history):
    e = estimate_many(db_session, [with_history], T(18, 0), use_history=False)[with_history]
    assert e.status == EtaStatus.schedule_only


def test_history_before_cuts_history(db_session, with_history):
    e = estimate_many(db_session, [with_history], T(18, 0), history_before=weeks_ago(2))[with_history]
    assert e.status == EtaStatus.schedule_only


def test_passed_by_arrival_record(db_session, stop, add_arrival):
    add_arrival(stop, DAY, T(18, 48), evidence_at=T(18, 50))
    e = estimate(db_session, stop, T(19, 0))
    assert e.status == EtaStatus.passed
    assert e.eta is None and e.eta_low is None and e.eta_high is None
    assert e.scheduled_start == T(19, 0)


def test_arrival_with_future_evidence_is_ignored(db_session, stop, add_arrival):
    add_arrival(stop, DAY, T(19, 3), evidence_at=T(19, 10))
    assert estimate(db_session, stop, T(19, 5)).status == EtaStatus.schedule_only


def test_passed_after_eta_high(db_session, stop):
    _, high = offsets()
    assert estimate(db_session, stop, T(19, 0) + high).status == EtaStatus.schedule_only
    assert estimate(db_session, stop, T(19, 1) + high).status == EtaStatus.passed


def test_stale(db_session, stop, add_ping):
    add_ping(CAR, 0.01, T(17, 0))
    e = estimate(db_session, stop, T(18, 0))
    assert e.status == EtaStatus.stale
    assert e.data_time == T(17, 0)
    assert e.method == "schedule" and e.eta == T(19, 0)


def test_future_gps_is_not_used(db_session, stop, add_ping):
    add_ping(CAR, 0.01, T(17, 0))
    add_ping(CAR, 0.01, T(18, 30))  # after at
    assert estimate(db_session, stop, T(18, 0)).data_time == T(17, 0)


def test_no_gps_today_is_not_stale(db_session, stop, add_ping):
    add_ping(CAR, 0.01, T(19, 0, DAY - timedelta(days=1)))
    assert estimate(db_session, stop, T(18, 0)).status == EtaStatus.schedule_only


def test_stop_without_car_licence_uses_schedule(db_session, add_stop, add_ping):
    sid = add_stop(1, slots=EVENING, car_licence=None)
    add_ping(CAR, 0.01, T(17, 0))
    assert estimate(db_session, sid, T(18, 0)).status == EtaStatus.schedule_only


def test_hidden_and_unknown_stops_are_absent(db_session, add_stop):
    suspect = add_stop(1, level="suspect", slots=EVENING)
    unlocated = add_stop(2, with_geom=False, slots=EVENING)
    visible = add_stop(3, slots=EVENING)
    result = estimate_many(db_session, [suspect, unlocated, visible, 999999999], T(18, 0))
    assert set(result) == {visible}
    assert estimate(db_session, suspect, T(18, 0)) is None
    assert estimate(db_session, 999999999, T(18, 0)) is None
