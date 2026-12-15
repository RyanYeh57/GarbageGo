from datetime import datetime, time

import pytest

from app.core.clock import TAIPEI
from app.modules.gis.service import MAX_NEARBY, find_nearby_stops
from tests.conftest import MONDAY, USER

CHRISTMAS = datetime(2026, 12, 25, 18, 0, tzinfo=TAIPEI)  # national holiday, a Friday


def nearby(session, radius=500, at=MONDAY):
    return find_nearby_stops(session, lat=USER[0], lon=USER[1], radius_m=radius, at=at)


def test_returns_stops_inside_radius_sorted_by_distance(db_session, add_stop):
    far = add_stop(1, 0.003)   # ~333 m
    near = add_stop(2, 0.001)  # ~111 m
    add_stop(3, 0.01)          # ~1110 m, outside 500 m
    result = nearby(db_session)
    assert [s.id for s in result] == [near, far]
    assert 100 <= result[0].distance_m <= 120
    assert result[0].address == "臺中市西區測試路2號"
    assert result[0].lat == pytest.approx(USER[0] + 0.001)


def test_radius_widens_search(db_session, add_stop):
    add_stop(1, 0.01)
    assert len(nearby(db_session, radius=2000)) == 1


def test_returns_at_most_the_nearest_limit(db_session, add_stop):
    ids = [add_stop(i, 0.0001 * i) for i in range(MAX_NEARBY + 1)]  # ~11 m apart
    assert [s.id for s in nearby(db_session, radius=2000)] == ids[:MAX_NEARBY]  # farthest one dropped


def test_skips_suspect_and_missing_coordinates(db_session, add_stop):
    add_stop(1, level="suspect")
    add_stop(2, with_geom=False)
    assert nearby(db_session) == []


def test_tgos_coordinates_are_reported_as_approximate(db_session, add_stop):
    add_stop(1, level="tgos", source="tgos")
    assert nearby(db_session)[0].geocode_level.value == "approx_nearby_number"


def test_today_slots_follow_weekday_of_at(db_session, add_stop):
    add_stop(1, slots=[
        (1, "recycle", time(19, 0), time(19, 10)),
        (1, "general", time(18, 50), time(19, 0)),
        (2, "general", time(20, 0), time(20, 10)),  # Tuesday, not today
    ])
    slots = nearby(db_session)[0].today_slots
    assert [(s.kind.value, s.start) for s in slots] == [("general", time(18, 50)), ("recycle", time(19, 0))]


def test_holiday_keeps_stop_but_has_no_slots(db_session, add_stop):
    add_stop(1, slots=[(5, "general", time(19, 0), time(19, 10))])
    result = nearby(db_session, at=CHRISTMAS)
    assert len(result) == 1
    assert result[0].today_slots == []


def test_endpoint_uses_database(client_with_db, add_stop):
    add_stop(1, slots=[(1, "general", time(19, 0), time(19, 10))])
    r = client_with_db.get("/stops/nearby", params={"lat": USER[0], "lon": USER[1], "at": "2026-12-07T18:00:00"})
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 1
    assert body[0]["today_slots"] == [{"kind": "general", "start": "19:00:00", "end": "19:10:00"}]
    assert "[假資料]" not in body[0]["address"]


def test_find_nearby_stops_limit_none_returns_all(db_session, add_stop):
    for n in range(1, MAX_NEARBY + 3):
        add_stop(n, dlat=0.00005 * n, slots=[(1, "general", time(19, 0), time(19, 0))])
    assert len(nearby(db_session)) == MAX_NEARBY
    everything = find_nearby_stops(db_session, lat=USER[0], lon=USER[1], radius_m=500, at=MONDAY, limit=None)
    assert len(everything) == MAX_NEARBY + 2
