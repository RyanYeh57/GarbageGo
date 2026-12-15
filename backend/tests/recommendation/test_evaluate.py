from datetime import date, datetime, time, timedelta

import pytest

from app.api.schemas import GeocodeLevel, ScheduleSlot, StopCandidate, WasteKind
from app.core.clock import TAIPEI
from app.modules.gis.service import _straight_m
from app.modules.recommendation import evaluate
from app.modules.recommendation.evaluate import (
    METHODS, Anchor, Question, ask_one, judge, load_anchors, load_truth, make_questions, nearest_pick, offset_point,
)
from tests.conftest import USER

NOV9 = date(2026, 11, 9)  # Monday, day_index 1
EVENING_MON = [(1, "general", time(19, 0), time(19, 0))]  # add_stop puts it ~111 m north of USER (~120 s walk)
HISTORY_BEFORE = date(2026, 11, 7)


def T(h, m, day=NOV9):
    return datetime.combine(day, time(h, m), TAIPEI)


Q = Question(NOV9, *USER, T(18, 30))


def candidate(stop_id, slots):
    return StopCandidate(id=stop_id, area="西區", village="測試里", address=f"測試路{stop_id}號", lat=24.1477,
                         lon=120.6736, geocode_level=GeocodeLevel.exact, distance_m=100 * stop_id,
                         today_slots=[ScheduleSlot(kind=WasteKind(k), start=s, end=e) for k, s, e in slots])


def test_offset_point_distance():
    lat, lon = offset_point(24.1477, 120.6736, 250, 37)
    assert _straight_m(24.1477, 120.6736, lat, lon) == pytest.approx(250, abs=0.5)


def test_make_questions_fixed_seed_and_ranges():
    a = Anchor(1, 24.1477, 120.6736, NOV9, T(19, 0))
    qs = make_questions([a], 200, seed=42)
    assert qs == make_questions([a], 200, seed=42)
    for q in qs:
        assert 100 - 0.5 <= _straight_m(a.lat, a.lon, q.lat, q.lon) <= 400 + 0.5
        assert a.start - timedelta(minutes=60) <= q.at <= a.start
        assert q.at.second == 0 and q.at.tzinfo is not None and q.service_date == a.service_date


def test_judge_equal_time_is_caught():
    assert judge([T(19, 5)], T(19, 5)) == ("caught", 0.0)


def test_judge_one_second_late_is_missed():
    assert judge([T(19, 5)], T(19, 5) + timedelta(seconds=1)) == ("missed", None)


def test_judge_no_record_is_unknown():
    assert judge([], T(19, 5)) == ("unknown", None)


def test_judge_any_later_record_is_caught():
    assert judge([T(18, 0), T(19, 30)], T(19, 0)) == ("caught", 30.0)


def test_nearest_pick_skips_ended_and_non_general():
    ended = candidate(1, [("general", time(18, 0), time(18, 0))])
    recycle = candidate(2, [("recycle", time(19, 0), time(19, 0))])
    ok = candidate(3, [("general", time(19, 0), time(19, 0))])
    assert nearest_pick([ended, recycle, ok], T(18, 30)).id == 3
    assert nearest_pick([ended], T(18, 30)) is None


def test_ask_one_caught(db_session, add_stop, add_arrival):
    sid = add_stop(1, slots=EVENING_MON)
    add_arrival(sid, NOV9, T(19, 5))
    r = ask_one(db_session, Q, load_truth(db_session, NOV9, NOV9), HISTORY_BEFORE)
    assert r.catchable
    for m in METHODS:
        assert r.picks[m].outcome == "caught"
    assert r.picks["full"].wait_min == pytest.approx(33, abs=1)


def test_ask_one_missed(db_session, add_stop, add_arrival):
    sid = add_stop(1, slots=EVENING_MON)
    add_arrival(sid, NOV9, T(18, 31), evidence_at=T(18, 31))
    r = ask_one(db_session, Q, load_truth(db_session, NOV9, NOV9), HISTORY_BEFORE)
    assert not r.catchable
    assert r.picks["full"].outcome == "missed"


def test_ask_one_unknown_without_record(db_session, add_stop):
    add_stop(1, slots=EVENING_MON)
    r = ask_one(db_session, Q, {}, HISTORY_BEFORE)
    assert r.picks["full"].outcome == "unknown"


def test_ask_one_redetects_instead_of_reading_backfill(db_session, add_stop, add_arrival):
    sid = add_stop(1, slots=EVENING_MON)
    add_arrival(sid, NOV9, T(18, 20), evidence_at=T(18, 20))  # backfill only, no GPS pings
    r = ask_one(db_session, Q, load_truth(db_session, NOV9, NOV9), HISTORY_BEFORE)
    assert r.picks["full"].outcome == "missed"  # a primary was given: backfill not read as passed


def test_ask_one_caught_implies_catchable(db_session, add_stop, add_arrival):
    for n, minute in ((1, 5), (2, 40), (3, 25)):
        sid = add_stop(n, dlat=0.001 * n, slots=EVENING_MON)
        add_arrival(sid, NOV9, T(19, minute))
    r = ask_one(db_session, Q, load_truth(db_session, NOV9, NOV9), HISTORY_BEFORE)
    assert all(p.outcome != "caught" or r.catchable for p in r.picks.values())


def test_load_anchors_skips_slots_before_1am(db_session, add_stop, add_arrival, monkeypatch):
    monkeypatch.setattr(evaluate, "MIN_DAY_ARRIVALS", 1)
    early = add_stop(1, slots=[(1, "general", time(0, 30), time(0, 30))])
    late = add_stop(2, dlat=0.002, slots=EVENING_MON)
    add_arrival(late, NOV9, T(19, 5))
    ids = {a.stop_id for a in load_anchors(db_session, NOV9, NOV9)}
    assert late in ids and early not in ids
