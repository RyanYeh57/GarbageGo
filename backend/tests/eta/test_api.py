from datetime import time

EVENING = [(1, "general", time(19, 0), time(19, 0))]


def test_eta_endpoint_schedule_only(client_with_db, add_stop):
    sid = add_stop(1, slots=EVENING)
    r = client_with_db.get(f"/stops/{sid}/eta", params={"at": "2026-10-05T18:00:00"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "schedule_only"
    assert body["eta"] == "2026-10-05T19:00:00+08:00"
    assert body["method"] == "schedule"
    assert body["scheduled_start"] == "2026-10-05T19:00:00+08:00"


def test_eta_endpoint_hidden_stop_404(client_with_db, add_stop):
    sid = add_stop(1, level="suspect", slots=EVENING)
    r = client_with_db.get(f"/stops/{sid}/eta", params={"at": "2026-10-05T18:00:00"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "stop_not_found"


def test_eta_endpoint_unknown_stop_404(client_with_db):
    r = client_with_db.get("/stops/999999999/eta")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "stop_not_found"
