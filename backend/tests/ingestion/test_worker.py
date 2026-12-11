import json
import logging
from contextlib import nullcontext
from datetime import UTC, date, datetime, time, timedelta

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.core.clock import TAIPEI
from app.core.config import Settings
from app.modules.ingestion import worker
from app.modules.ingestion.worker import FetchError, fetch_snapshot, next_run, round_once, run_forever, run_round
from tests.conftest import MONDAY, USER

URL = "https://example.test/gps"


def at(h, m, s=0):
    return datetime(2026, 12, 11, h, m, s, tzinfo=TAIPEI)


@pytest.mark.parametrize("now, expected", [
    (at(10, 0), at(10, 2)),
    (at(10, 2), at(10, 7)),
    (at(10, 6, 59), at(10, 7)),
    (at(10, 58), at(11, 2)),
    (at(10, 8), at(10, 12)),  # overran from 10:02 -> skip 10:07, no catch-up
])
def test_next_run_aligns_to_offset(now, expected):
    assert next_run(now, 5, 2) == expected


def test_gps_settings_defaults():
    s = Settings()
    assert s.gps_api_url.endswith("rid=c923ad20-2ec6-43b9-b3ab-54527e99f7bc")
    assert (s.gps_poll_every_min, s.gps_poll_offset_min, s.gps_fetch_timeout_s) == (5, 2, 10)


def client_returning(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_returns_array():
    c = client_returning(lambda req: httpx.Response(200, json=[{"car": "A"}]))
    assert fetch_snapshot(c, URL) == [{"car": "A"}]


def test_fetch_empty_array_is_not_error():
    c = client_returning(lambda req: httpx.Response(200, json=[]))
    assert fetch_snapshot(c, URL) == []


def _timeout(req):
    raise httpx.ReadTimeout("slow", request=req)


@pytest.mark.parametrize("handler, reason", [
    (_timeout, "ReadTimeout"),
    (lambda req: httpx.Response(500), "HTTP 500"),
    (lambda req: httpx.Response(200, content=b"<html>"), "bad JSON"),
    (lambda req: httpx.Response(200, json={"error": "x"}), "not an array"),
])
def test_fetch_failures_raise_fetch_error(handler, reason):
    with pytest.raises(FetchError, match=reason):
        fetch_snapshot(client_returning(handler), URL)


# --- one round against the test database (MONDAY = 2026-12-07 18:00 Taipei, day_index 1) ---

def record(car, dlat, hhmmss, lon=USER[1]):
    """One 83558 record dlat degrees north of USER on 2026-12-07."""
    return {"lineid": "1", "car": car, "time": f"20261207T{hhmmss}", "location": "臺中市西區 測試路",
            "X": str(lon), "Y": f"{USER[0] + dlat:.6f}", "SpeedValue": "0", "OverSpeed": "N"}


def snapshot_client(records):
    body = json.dumps(records).encode()  # ASCII-escaped, so odd characters survive the mock
    return client_returning(lambda req: httpx.Response(200, content=body))


def boom(*args, **kwargs):
    raise OperationalError("INSERT SECRET-SQL", {"lon": 120.6736}, Exception("x"))


def vo_rows(session):
    return session.execute(text("SELECT car, source, collected_at FROM vehicle_observations ORDER BY car")).all()


def test_round_writes_valid_rows(db_session):
    recs = [record("A", 0, "180000"), record("B", 0, "180000"), record("C", 0, "180000", lon=0.0)]
    rep = run_round(db_session, snapshot_client(recs), URL, MONDAY)
    assert (rep.fetched, rep.rejected, rep.inserted) == (3, 1, 2)
    rows = vo_rows(db_session)
    assert [r.car for r in rows] == ["A", "B"]
    assert all(r.source == "api" and r.collected_at == MONDAY for r in rows)


def test_second_identical_round_inserts_nothing(db_session):
    recs = [record("A", 0, "180000")]
    run_round(db_session, snapshot_client(recs), URL, MONDAY)
    assert run_round(db_session, snapshot_client(recs), URL, MONDAY).inserted == 0


def test_empty_snapshot_is_success(db_session):
    rep = run_round(db_session, snapshot_client([]), URL, MONDAY)
    assert (rep.fetched, rep.inserted) == (0, 0)


def test_round_recomputes_today_arrivals(db_session, add_stop, add_ping):
    stop = add_stop(1, dlat=0, slots=[(1, "general", time(18, 0), time(18, 0))])
    add_ping("KED-0001", -0.002, MONDAY - timedelta(minutes=5))
    rep = run_round(db_session, snapshot_client([record("KED-0001", 0.002, "180000")]), URL, MONDAY)
    assert rep.arrivals == 1
    assert tuple(db_session.execute(text("SELECT stop_id, service_date FROM stop_arrivals")).one()) == (
        stop, MONDAY.date())


def test_failure_in_recompute_rolls_back_gps(db_session, monkeypatch):
    monkeypatch.setattr(worker, "detect_arrivals", boom)
    with pytest.raises(OperationalError):
        run_round(db_session, snapshot_client([record("A", 0, "180000")]), URL, MONDAY)
    assert vo_rows(db_session) == []


def test_fetch_failure_writes_nothing_and_round_once_returns_false(db_session):
    c = client_returning(lambda req: httpx.Response(500))
    assert round_once(lambda: nullcontext(db_session), c, URL, MONDAY) is False
    assert vo_rows(db_session) == []


def test_success_log_has_counts_but_no_location(db_session, caplog):
    caplog.set_level(logging.INFO, logger="garbagego.worker")
    assert round_once(lambda: nullcontext(db_session), snapshot_client([record("A", 0, "180000")]), URL, MONDAY)
    assert "inserted=1" in caplog.text
    assert "測試路" not in caplog.text and str(USER[1]) not in caplog.text and str(USER[0]) not in caplog.text


def test_db_error_log_has_type_only(db_session, monkeypatch, caplog):  # Review Focus 1
    monkeypatch.setattr(worker, "detect_arrivals", boom)
    ok = round_once(lambda: nullcontext(db_session), snapshot_client([record("A", 0, "180000")]), URL, MONDAY)
    assert ok is False
    assert "OperationalError" in caplog.text
    assert "120.6736" not in caplog.text and "SECRET-SQL" not in caplog.text


def test_non_dict_items_are_rejected(db_session):  # Review Focus 2
    rep = run_round(db_session, snapshot_client([record("A", 0, "180000"), None, "x"]), URL, MONDAY)
    assert (rep.fetched, rep.rejected, rep.inserted) == (3, 2, 1)


def test_duplicate_inside_one_snapshot(db_session):  # Review Focus 3
    r = record("A", 0, "180000")
    assert run_round(db_session, snapshot_client([r, r]), URL, MONDAY).inserted == 1


def test_today_is_taipei_date(db_session, monkeypatch):  # Review Focus 4
    seen = []
    monkeypatch.setattr(worker, "detect_arrivals", lambda s, a, b: seen.append((a, b)) or 0)
    run_round(db_session, snapshot_client([]), URL, datetime(2026, 12, 11, 0, 1, tzinfo=TAIPEI).astimezone(UTC))
    assert seen == [(date(2026, 12, 11), date(2026, 12, 11))]


def test_round_once_survives_db_down(caplog):  # Review Focus 5
    def down():
        raise OperationalError("connect", {}, Exception("refused"))
    assert round_once(down, snapshot_client([]), URL, MONDAY) is False
    assert "failed" in caplog.text


# --- loop and entry point ---

def test_run_forever_runs_now_then_on_alignment_until_stopped():
    clock = iter([at(10, 0, 30), at(10, 0, 40), at(10, 2), at(10, 2, 10)])  # 3rd: round start
    ran, waits = [], []

    def wait(seconds):
        waits.append(seconds)
        return len(waits) == 2  # stop during the second wait

    run_forever(ran.append, every_min=5, offset_min=2, now=lambda: next(clock), wait=wait)
    assert ran == [at(10, 0, 30), at(10, 2)]
    assert waits == [80.0, 290.0]


def test_main_exits_1_without_database_url(monkeypatch):
    monkeypatch.setattr(worker, "get_settings", lambda: Settings(database_url=""))
    assert worker.main() == 1


def test_run_forever_early_wakeup_does_not_repeat_a_round():
    # wait() can return a little early (VM clock drift seen in Docker): the clock still reads
    # 10:01:59.5 after the 10:02 round. The next round must be 10:07, not 10:02 again.
    early = datetime(2026, 12, 11, 10, 1, 59, 500000, tzinfo=TAIPEI)
    clock = iter([at(10, 0, 30), at(10, 0, 40), early, early])
    ran, waits = [], []

    def wait(seconds):
        waits.append(seconds)
        return len(waits) == 2

    run_forever(ran.append, every_min=5, offset_min=2, now=lambda: next(clock), wait=wait)
    assert ran == [at(10, 0, 30), early]
    assert waits == [80.0, 300.5]


def test_bad_speed_keeps_the_record_without_speed(db_session):  # final review #1
    recs = [record("A", 0, "180000") | {"SpeedValue": "inf"}, record("B", 0, "180000") | {"SpeedValue": "1e20"},
            record("C", 0, "180000")]
    rep = run_round(db_session, snapshot_client(recs), URL, MONDAY)
    assert (rep.rejected, rep.inserted) == (0, 3)
    speeds = db_session.execute(text("SELECT car, speed FROM vehicle_observations ORDER BY car")).all()
    assert [tuple(r) for r in speeds] == [("A", None), ("B", None), ("C", 0)]


def test_unstorable_text_rejects_only_that_record(db_session):  # final review #1
    recs = [record("A", 0, "180000") | {"location": "x\x00y"}, record("B", 0, "180000") | {"location": "\ud800"},
            record("C", 0, "180000")]
    rep = run_round(db_session, snapshot_client(recs), URL, MONDAY)
    assert (rep.fetched, rep.rejected, rep.inserted) == (3, 2, 1)
    assert [r.car for r in vo_rows(db_session)] == ["C"]


def test_round_is_stamped_with_actual_start_after_sleep():  # final review #2
    # The host slept through 10:02: wait() returns at 15:30. collected_at must be the real fetch time.
    clock = iter([at(10, 0, 30), at(10, 0, 40), at(15, 30), at(15, 30, 5)])
    ran, waits = [], []

    def wait(seconds):
        waits.append(seconds)
        return len(waits) == 2

    run_forever(ran.append, every_min=5, offset_min=2, now=lambda: next(clock), wait=wait)
    assert ran == [at(10, 0, 30), at(15, 30)]
    assert waits == [80.0, 115.0]  # next slot 15:32, not 10:07
