from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import text

from app.core.clock import TAIPEI
from app.modules.eta.arrivals import detect_arrivals, detect_as_of

MON = date(2026, 10, 5)  # Monday -> day_index 1
TUE = date(2026, 10, 6)
CAR = "KED-0001"
EVENING = [(1, "general", time(19, 0), time(19, 0))]


def T(h, m, day=MON):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TAIPEI)


def arrival_rows(session):
    return session.execute(text(
        "SELECT arrived_at, evidence_at, method, service_date, early_pass_at FROM stop_arrivals ORDER BY id"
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
    assert row.early_pass_at is None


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


# --- only passes near the slot count (docs/specs/2026-12-08-eta-passed-window-design.md §4) ---
# Slot 19:00 -> passes count from 18:30 to 19:45; GPS is still read from 18:00 to 20:30.

def test_pass_before_window_is_ignored(db_session, stop, add_ping):
    add_ping(CAR, -0.002, T(18, 15))  # passes at 18:20: inside the GPS range, before 18:30
    add_ping(CAR, 0.002, T(18, 25))
    assert detect_arrivals(db_session, MON, MON) == 0


@pytest.mark.parametrize("first,counts", [((19, 35), 1), ((19, 50), 0)])  # passes at 19:40 / 19:55
def test_pass_after_window(db_session, stop, add_ping, first, counts):
    add_ping(CAR, -0.002, T(*first))
    add_ping(CAR, 0.002, T(*first) + timedelta(minutes=10))
    assert detect_arrivals(db_session, MON, MON) == counts


# Both first pings are before 18:30; only the interpolated pass time decides.
@pytest.mark.parametrize("first,counts", [((18, 20), 0), ((18, 26), 1)])  # passes at 18:27 / 18:33
def test_pass_window_uses_interpolated_time(db_session, stop, add_ping, first, counts):
    add_ping(CAR, -0.002, T(*first))
    add_ping(CAR, 0.002, T(*first) + timedelta(minutes=14))
    assert detect_arrivals(db_session, MON, MON) == counts


def test_picks_pass_closest_to_slot_time(db_session, stop, add_ping):
    add_ping(CAR, 0, T(18, 40))  # 0 m, 20 min before the slot
    add_ping(CAR, 0.0007, T(19, 10))  # ~78 m, 10 min after: closer in time wins
    detect_arrivals(db_session, MON, MON)
    [row] = arrival_rows(db_session)
    assert row.arrived_at == T(19, 10)


# --- early_pass_at: the pass a live worker saw habit_gap_min before arrived_at (maybe_passed spec §5.1) ---

def test_backfill_early_pass_matches_live_pick(db_session, stop, add_ping):
    add_ping(CAR, 0, T(18, 35))  # 0 m, 25 min before the slot
    add_ping(CAR, 0.0007, T(18, 45))  # ~78 m, 15 min before: closer to the slot
    add_ping(CAR, 0, T(19, 0))  # the day's arrival
    detect_arrivals(db_session, MON, MON)
    [row] = arrival_rows(db_session)
    assert row.arrived_at == T(19, 0)
    assert row.early_pass_at == T(18, 45)
    [live] = detect_as_of(db_session, MON, row.arrived_at - timedelta(minutes=10), [stop], [])
    assert live.arrived_at == row.early_pass_at


# The early pass's evidence must be at or before arrived_at - 10 min = 18:50.
@pytest.mark.parametrize("first,expected", [((18, 50), T(18, 50)), ((18, 51), None)])
def test_early_pass_gap_boundary(db_session, stop, add_ping, first, expected):
    add_ping(CAR, 0.0007, T(*first))  # ~78 m
    add_ping(CAR, 0, T(19, 0))  # the day's arrival
    detect_arrivals(db_session, MON, MON)
    [row] = arrival_rows(db_session)
    assert row.arrived_at == T(19, 0)
    assert row.early_pass_at == expected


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


# --- detect_as_of: what a live worker would have recorded by `at` ----------------------------

def test_detect_as_of_ignores_later_pings(db_session, stop, add_ping):
    add_ping(CAR, 0.0007, T(18, 40))  # ~78 m, first pass (20 min before the slot)
    add_ping(CAR, 0, T(19, 0))  # on the slot: the day's arrival
    detect_arrivals(db_session, MON, MON)
    [full_day] = arrival_rows(db_session)
    assert full_day.arrived_at == T(19, 0)
    [row] = detect_as_of(db_session, MON, T(18, 50), [stop], [])
    assert (row.stop_id, row.arrived_at, row.evidence_at) == (stop, T(18, 40), T(18, 40))
    assert detect_as_of(db_session, MON, T(18, 35), [stop], []) == []


def test_detect_as_of_ignores_pass_before_window(db_session, stop, add_ping):
    add_ping(CAR, 0, T(18, 10))  # a drive-by before 18:30
    assert detect_as_of(db_session, MON, T(18, 50), [stop], []) == []


def test_detect_as_of_scopes_to_stops_and_cars(db_session, add_stop, add_ping):
    a = add_stop(1, dlat=0, slots=EVENING)
    b = add_stop(2, dlat=0.01, slots=EVENING, car_licence="KED-0002")
    add_ping(CAR, 0, T(19, 0))
    add_ping("KED-0002", 0.01, T(19, 0))
    assert [r.stop_id for r in detect_as_of(db_session, MON, T(20, 0), [a], [])] == [a]
    assert [r.stop_id for r in detect_as_of(db_session, MON, T(20, 0), [], ["KED-0002"])] == [b]
    [row] = detect_as_of(db_session, MON, T(20, 0), [], ["KED-0002"])
    assert (row.car, row.start_time, row.end_time) == ("KED-0002", time(19, 0), time(19, 0))
