"""Integration: assignment + detection against the test database (skipped without TEST_DATABASE_URL).

Two stops on the same 84004 plate P, Tuesday 19:00-19:10. Truck P never comes near; truck R drives straight
through both stops every Tuesday, so the route truck R must replace the plate.
"""
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import text

from app.core.clock import TAIPEI
from app.core.config import Settings
from app.modules.arrivals import service

TUESDAYS = [date(2026, 11, 3), date(2026, 11, 10), date(2026, 11, 17), date(2026, 11, 24)]
DETECT_DAY = date(2026, 12, 1)  # Tuesday
MONDAY = date(2026, 11, 30)
LAT = 24.150
STOPS = {1: 120.680, 2: 120.682}  # ~200 m apart on the same latitude
SETTINGS = Settings()


def add_obs(session, car, when: datetime, lon, lat, lag_min=2):
    session.execute(text(
        "INSERT INTO vehicle_observations (car, observed_at, collected_at, geom, source, raw) "
        "VALUES (:car, :t, :c, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), 'historical', '{}')"),
        {"car": car, "t": when, "c": when + timedelta(minutes=lag_min), "lon": lon, "lat": lat})


def drive_through(session, car, d):
    """R: 19:00 west of both stops -> 19:05 east of both stops (one 5-minute segment)."""
    add_obs(session, car, datetime(d.year, d.month, d.day, 19, 0, tzinfo=TAIPEI), 120.676, LAT)
    add_obs(session, car, datetime(d.year, d.month, d.day, 19, 5, tzinfo=TAIPEI), 120.686, LAT)


@pytest.fixture
def world(db_session):
    s = db_session
    for sid, lon in STOPS.items():
        s.execute(text(
            "INSERT INTO collection_stops (id, source_index, area, village, caption, task_type, car_licence, geom, geocode_level) "
            "VALUES (:id, :id, '南區', '某里', '某路', '沿街', 'P', ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), 'exact')"),
            {"id": sid, "lon": lon, "lat": LAT})
        s.execute(text("INSERT INTO collection_schedules (stop_id, day_index, kind, start_time, end_time) "
                       "VALUES (:id, 2, 'general', '19:00', '19:10')"), {"id": sid})
    for d in TUESDAYS + [DETECT_DAY]:
        drive_through(s, "R", d)
        add_obs(s, "P", datetime(d.year, d.month, d.day, 19, 0, tzinfo=TAIPEI), 120.70, 24.20)  # far away
    return s


def test_assign_week_switches_to_route_truck(world):
    report = service.assign_week(world, MONDAY, SETTINGS, no_collection_days={})
    rows = world.execute(text("SELECT stop_id, weekday, car, car_source, plate_car, evidence_days, window_days "
                              "FROM stop_car_assignments WHERE valid_from = :m ORDER BY stop_id"), {"m": MONDAY}).all()
    assert [(r.stop_id, r.weekday, r.car, r.car_source, r.plate_car) for r in rows] == \
        [(1, 2, "R", "route", "P"), (2, 2, "R", "route", "P")]
    assert all(r.evidence_days == 4 and r.window_days == 4 for r in rows)
    assert report.route == 2


def test_no_collection_day_is_not_a_window_day(world):
    service.assign_week(world, MONDAY, SETTINGS, no_collection_days={date(2026, 11, 10): "test"})
    r = world.execute(text("SELECT evidence_days, window_days FROM stop_car_assignments WHERE stop_id = 1")).one()
    assert (r.evidence_days, r.window_days) == (3, 3)


def test_detect_day_writes_first_pass_of_assigned_truck(world):
    service.assign_week(world, MONDAY, SETTINGS, no_collection_days={})
    report = service.detect_day(world, DETECT_DAY, SETTINGS, no_collection_days={})
    rows = world.execute(text("SELECT stop_id, car, car_source, method, arrived_at, evidence_at, n_passes "
                              "FROM stop_arrivals WHERE service_date = :d ORDER BY stop_id"), {"d": DETECT_DAY}).all()
    assert [(r.stop_id, r.car, r.car_source, r.method, r.n_passes) for r in rows] == \
        [(1, "R", "route", "gps_segment", 1), (2, "R", "route", "gps_segment", 1)]
    end_fix_known = datetime(2026, 12, 1, 19, 7, tzinfo=TAIPEI)
    assert all(r.evidence_at == end_fix_known for r in rows)
    assert rows[0].arrived_at < rows[1].arrived_at  # truck drives west -> east
    assert report.slots == 2 and report.arrivals == 2


def test_detect_day_is_repeatable(world):
    service.assign_week(world, MONDAY, SETTINGS, no_collection_days={})
    service.detect_day(world, DETECT_DAY, SETTINGS, no_collection_days={})
    service.detect_day(world, DETECT_DAY, SETTINGS, no_collection_days={})
    assert world.execute(text("SELECT count(*) FROM stop_arrivals")).scalar() == 2


def test_detect_without_assignment_uses_plate(world):
    report = service.detect_day(world, DETECT_DAY, SETTINGS, no_collection_days={})
    assert report.arrivals == 0  # plate truck P never comes near


def test_listed_no_collection_day_writes_nothing(world):
    service.assign_week(world, MONDAY, SETTINGS, no_collection_days={})
    report = service.detect_day(world, DETECT_DAY, SETTINGS, no_collection_days={DETECT_DAY: "颱風"})
    assert report.skipped_reason == "颱風"
    assert world.execute(text("SELECT count(*) FROM stop_arrivals")).scalar() == 0


def test_future_assignment_is_not_used(world):
    service.assign_week(world, MONDAY, SETTINGS, no_collection_days={})
    world.execute(text("INSERT INTO stop_car_assignments (stop_id, weekday, valid_from, car, car_source, plate_car, "
                       "evidence_days, window_days, computed_at) VALUES (1, 2, '2026-12-07', 'X', 'route', 'P', 4, 4, now())"))
    service.detect_day(world, DETECT_DAY, SETTINGS, no_collection_days={})
    assert world.execute(text("SELECT car FROM stop_arrivals WHERE stop_id = 1")).scalar() == "R"
