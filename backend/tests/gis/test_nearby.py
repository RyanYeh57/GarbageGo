from datetime import datetime, time

import pytest
from sqlalchemy import text

from app.core.clock import TAIPEI
from app.modules.gis.service import MAX_NEARBY, find_nearby_stops

USER = (24.1477, 120.6736)  # (lat, lon)
MONDAY = datetime(2026, 12, 7, 18, 0, tzinfo=TAIPEI)
CHRISTMAS = datetime(2026, 12, 25, 18, 0, tzinfo=TAIPEI)  # national holiday, a Friday


def add_stop(session, source_index, dlat, level="exact", source="local", slots=(), with_geom=True):
    """Insert a stop dlat degrees north of USER (0.001 deg ~ 111 m). slots: (day_index, kind, start, end)."""
    geom = "ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)" if with_geom else "NULL"
    stop_id = session.execute(
        text("INSERT INTO collection_stops (source_index, area, village, caption, task_type, car_licence, "
             f"geom, geocode_source, geocode_level) VALUES (:si, '西區', '測試里', :cap, 'general', 'KED-0001', "
             f"{geom}, :src, :lvl) RETURNING id"),
        {"si": source_index, "cap": f"臺中市西區測試路{source_index}號", "lat": USER[0] + dlat, "lon": USER[1],
         "src": source if with_geom else None, "lvl": level if with_geom else None},
    ).scalar_one()
    for day_index, kind, start, end in slots:
        session.execute(
            text("INSERT INTO collection_schedules (stop_id, day_index, kind, start_time, end_time) "
                 "VALUES (:id, :d, :k, :s, :e)"),
            {"id": stop_id, "d": day_index, "k": kind, "s": start, "e": end},
        )
    return stop_id


def nearby(session, radius=500, at=MONDAY):
    return find_nearby_stops(session, lat=USER[0], lon=USER[1], radius_m=radius, at=at)


def test_returns_stops_inside_radius_sorted_by_distance(db_session):
    far = add_stop(db_session, 1, 0.003)   # ~333 m
    near = add_stop(db_session, 2, 0.001)  # ~111 m
    add_stop(db_session, 3, 0.01)          # ~1110 m, outside 500 m
    result = nearby(db_session)
    assert [s.id for s in result] == [near, far]
    assert 100 <= result[0].distance_m <= 120
    assert result[0].address == "臺中市西區測試路2號"
    assert result[0].lat == pytest.approx(USER[0] + 0.001)


def test_radius_widens_search(db_session):
    add_stop(db_session, 1, 0.01)
    assert len(nearby(db_session, radius=2000)) == 1


def test_returns_at_most_the_nearest_limit(db_session):
    ids = [add_stop(db_session, i, 0.0001 * i) for i in range(MAX_NEARBY + 1)]  # ~11 m apart
    assert [s.id for s in nearby(db_session, radius=2000)] == ids[:MAX_NEARBY]  # farthest one dropped


def test_skips_suspect_and_missing_coordinates(db_session):
    add_stop(db_session, 1, 0.001, level="suspect")
    add_stop(db_session, 2, 0.001, with_geom=False)
    assert nearby(db_session) == []


def test_tgos_coordinates_are_reported_as_approximate(db_session):
    add_stop(db_session, 1, 0.001, level="tgos", source="tgos")
    assert nearby(db_session)[0].geocode_level.value == "approx_nearby_number"


def test_today_slots_follow_weekday_of_at(db_session):
    add_stop(db_session, 1, 0.001, slots=[
        (1, "recycle", time(19, 0), time(19, 10)),
        (1, "general", time(18, 50), time(19, 0)),
        (2, "general", time(20, 0), time(20, 10)),  # Tuesday, not today
    ])
    slots = nearby(db_session)[0].today_slots
    assert [(s.kind.value, s.start) for s in slots] == [("general", time(18, 50)), ("recycle", time(19, 0))]


def test_holiday_keeps_stop_but_has_no_slots(db_session):
    add_stop(db_session, 1, 0.001, slots=[(5, "general", time(19, 0), time(19, 10))])
    result = nearby(db_session, at=CHRISTMAS)
    assert len(result) == 1
    assert result[0].today_slots == []


def test_endpoint_uses_database(client_with_db, db_session):
    add_stop(db_session, 1, 0.001, slots=[(1, "general", time(19, 0), time(19, 10))])
    r = client_with_db.get("/stops/nearby", params={"lat": USER[0], "lon": USER[1], "at": "2026-12-07T18:00:00"})
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 1
    assert body[0]["today_slots"] == [{"kind": "general", "start": "19:00:00", "end": "19:10:00"}]
    assert "[假資料]" not in body[0]["address"]
