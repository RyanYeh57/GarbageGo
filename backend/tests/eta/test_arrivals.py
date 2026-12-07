from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import text

from app.core.clock import TAIPEI
from app.modules.eta.arrivals import detect_arrivals

MON = date(2026, 10, 5)  # Monday -> day_index 1
TUE = date(2026, 10, 6)
CAR = "KED-0001"
EVENING = [(1, "general", time(19, 0), time(19, 0))]


def T(h, m, day=MON):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TAIPEI)


def arrival_rows(session):
    return session.execute(text(
        "SELECT arrived_at, evidence_at, method, service_date FROM stop_arrivals ORDER BY id"
    )).all()


@pytest.fixture
def stop(add_stop):
    return add_stop(1, dlat=0, slots=EVENING)


def test_interpolates_between_pings(db_session, stop, add_ping):
    # pings 222 m south at 19:00 and 222 m north at 19:10 -> passes the stop at 19:05
    add_ping(CAR, -0.002, T(19, 0))
    add_ping(CAR, 0.002, T(19, 10))
    assert detect_arrivals(db_session, MON, MON) == 1
    [row] = arrival_rows(db_session)
    assert abs(row.arrived_at - T(19, 5)) < timedelta(seconds=30)
    assert row.evidence_at == T(19, 10)
    assert row.method == "interpolated"
    assert row.service_date == MON


def test_far_segment_is_not_arrival(db_session, stop, add_ping):
    add_ping(CAR, -0.002, T(19, 0), dlon=0.002)
    add_ping(CAR, 0.002, T(19, 10), dlon=0.002)
    assert detect_arrivals(db_session, MON, MON) == 0
    assert arrival_rows(db_session) == []


def test_gap_over_15_min_is_not_linked(db_session, stop, add_ping):
    add_ping(CAR, -0.002, T(19, 0))
    add_ping(CAR, 0.002, T(19, 20))
    assert detect_arrivals(db_session, MON, MON) == 0


def test_lone_ping_counts_as_arrival(db_session, stop, add_ping):
    add_ping(CAR, 0.0005, T(19, 3))  # ~55 m north, no neighbours
    assert detect_arrivals(db_session, MON, MON) == 1
    [row] = arrival_rows(db_session)
    assert row.arrived_at == T(19, 3)
    assert row.evidence_at == T(19, 3)


def test_other_car_is_ignored(db_session, stop, add_ping):
    add_ping("XXX-9999", -0.002, T(19, 0))
    add_ping("XXX-9999", 0.002, T(19, 10))
    assert detect_arrivals(db_session, MON, MON) == 0


def test_outside_window_is_ignored(db_session, stop, add_ping):
    # window is 18:00..20:30; the car passes at 17:30
    add_ping(CAR, -0.002, T(17, 25))
    add_ping(CAR, 0.002, T(17, 35))
    assert detect_arrivals(db_session, MON, MON) == 0


def test_late_night_slot_keeps_service_date(db_session, add_stop, add_ping):
    add_stop(1, dlat=0, slots=[(1, "general", time(23, 40), time(23, 40))])
    add_ping(CAR, -0.002, T(0, 5, TUE))
    add_ping(CAR, 0.002, T(0, 15, TUE))
    assert detect_arrivals(db_session, MON, MON) == 1
    [row] = arrival_rows(db_session)
    assert row.service_date == MON
    assert abs(row.arrived_at - T(0, 10, TUE)) < timedelta(seconds=30)


def test_suspect_unlocated_and_holiday_skipped(db_session, add_stop, add_ping):
    add_stop(1, dlat=0, level="suspect", slots=EVENING)
    add_stop(2, with_geom=False, slots=EVENING)
    add_ping(CAR, 0, T(19, 0))
    assert detect_arrivals(db_session, MON, MON) == 0

    holiday = date(2026, 10, 10)  # Saturday, national holiday
    add_stop(3, dlat=0, slots=[(6, "general", time(19, 0), time(19, 0))])
    add_ping(CAR, 0, T(19, 0, holiday))
    assert detect_arrivals(db_session, holiday, holiday) == 0


def test_recycle_slot_is_ignored(db_session, add_stop, add_ping):
    add_stop(1, dlat=0, slots=[(1, "recycle", time(19, 0), time(19, 0))])
    add_ping(CAR, 0, T(19, 0))
    assert detect_arrivals(db_session, MON, MON) == 0


def test_rerun_overwrites(db_session, stop, add_ping):
    add_ping(CAR, -0.002, T(19, 0))
    add_ping(CAR, 0.002, T(19, 10))
    detect_arrivals(db_session, MON, MON)
    assert detect_arrivals(db_session, MON, MON) == 1
    assert len(arrival_rows(db_session)) == 1


def test_dry_run_writes_nothing(db_session, stop, add_ping):
    add_ping(CAR, -0.002, T(19, 0))
    add_ping(CAR, 0.002, T(19, 10))
    assert detect_arrivals(db_session, MON, MON, write=False) == 1
    assert arrival_rows(db_session) == []


def test_radius_param(db_session, stop, add_ping):
    add_ping(CAR, 0.0012, T(19, 0))  # ~133 m
    assert detect_arrivals(db_session, MON, MON, write=False) == 0
    assert detect_arrivals(db_session, MON, MON, radius_m=150, write=False) == 1
