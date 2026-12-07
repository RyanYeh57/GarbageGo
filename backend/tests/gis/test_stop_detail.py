from datetime import time

from app.modules.gis.service import get_stop_detail


def test_detail_has_weekly_slots_as_iso_weekdays(db_session, add_stop):
    stop_id = add_stop(1, slots=[
        (5, "general", time(19, 0), time(19, 10)),
        (1, "recycle", time(19, 0), time(19, 10)),
        (1, "general", time(18, 50), time(19, 0)),
    ])
    detail = get_stop_detail(db_session, stop_id)
    assert detail.address == "臺中市西區測試路1號"
    assert detail.car_licence == "KED-0001"
    assert [(w.weekday, w.kind.value, w.start) for w in detail.weekly] == [
        (1, "general", time(18, 50)), (1, "recycle", time(19, 0)), (5, "general", time(19, 0)),
    ]


def test_unknown_suspect_or_unlocated_stop_is_none(db_session, add_stop):
    suspect = add_stop(1, level="suspect")
    unlocated = add_stop(2, with_geom=False)
    assert get_stop_detail(db_session, 999999999) is None
    assert get_stop_detail(db_session, suspect) is None
    assert get_stop_detail(db_session, unlocated) is None


def test_missing_car_licence_is_empty_string(db_session, add_stop):
    stop_id = add_stop(1, car_licence=None)
    assert get_stop_detail(db_session, stop_id).car_licence == ""


def test_tgos_level_is_approximate(db_session, add_stop):
    stop_id = add_stop(1, level="tgos", source="tgos")
    assert get_stop_detail(db_session, stop_id).geocode_level.value == "approx_nearby_number"


def test_endpoint_uses_database(client_with_db, add_stop):
    stop_id = add_stop(1, slots=[(2, "general", time(19, 0), time(19, 10))])
    r = client_with_db.get(f"/stops/{stop_id}")
    assert r.status_code == 200
    assert r.json()["weekly"] == [{"weekday": 2, "kind": "general", "start": "19:00:00", "end": "19:10:00"}]


def test_endpoint_hidden_stop_is_404(client_with_db, add_stop):
    stop_id = add_stop(1, level="suspect")
    r = client_with_db.get(f"/stops/{stop_id}")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "stop_not_found"


def test_endpoint_id_beyond_db_integer_is_404(client_with_db):
    assert client_with_db.get(f"/stops/{2**31}").status_code == 404
    assert client_with_db.get("/stops/-1").status_code == 404
