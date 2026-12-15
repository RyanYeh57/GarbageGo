from datetime import date, datetime, time, timedelta

import pytest

from app.api.schemas import GeocodeLevel, ScheduleSlot, StopCandidate, WasteKind
from app.core.clock import TAIPEI
from app.modules.gis.service import _straight_m
from app.modules.recommendation.evaluate import Anchor, judge, make_questions, nearest_pick, offset_point

NOV9 = date(2026, 11, 9)  # Monday, day_index 1


def T(h, m, day=NOV9):
    return datetime.combine(day, time(h, m), TAIPEI)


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
