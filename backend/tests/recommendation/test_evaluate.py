from dataclasses import replace
from datetime import date, datetime, time, timedelta

import pytest

from app.api.schemas import GeocodeLevel, ScheduleSlot, StopCandidate, WasteKind
from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.modules.gis.service import _straight_m
from app.modules.recommendation import evaluate
from app.modules.recommendation.evaluate import (
    CI_STATS, METHODS, Anchor, Pick, Question, QuestionResult, ask_one, bootstrap_ci, judge, load_anchors, load_truth,
    make_questions, nearest_pick, offset_point, summarize,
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


D1, D2 = date(2026, 11, 9), date(2026, 11, 10)


def pick(outcome, wait=None, backup=False, status="live", walk_s=120):
    if outcome is None:
        return Pick(None, None, None, None, False)
    return Pick(outcome, status, walk_s, wait, backup)


def qr(day, catchable, **picks):
    return QuestionResult(day, catchable, {m: picks.get(m, pick(None)) for m in METHODS})


def test_summarize_rates():
    rs = [qr(D1, True, full=pick("caught", wait=4)), qr(D1, True, full=pick("missed", backup=True)),
          qr(D2, True, full=pick("unknown")), qr(D2, True, full=pick(None)), qr(D2, False, full=pick(None))]
    s = summarize(rs)["full"]
    assert (s.questions, s.answered, s.known, s.caught) == (5, 3, 2, 1)
    assert s.answer_rate == pytest.approx(3 / 5) and s.catch_rate == pytest.approx(1 / 2)
    assert s.backup_rate == pytest.approx(1.0)
    assert s.missed_opportunity_rate == pytest.approx(1 / 2)
    assert s.ceiling_rate == pytest.approx(4 / 5)
    assert s.wait_median == pytest.approx(4) and s.by_status == {"live": (1, 2)}


def test_summarize_no_answers_gives_none_rates():
    s = summarize([qr(D1, False, full=pick(None))])["full"]
    assert s.catch_rate is None and s.backup_rate is None and s.wait_median is None


def test_bootstrap_fixed_seed_and_single_day_is_point():
    rs = [qr(D1, True, full=pick("caught")), qr(D1, True, full=pick("missed"))]
    stat = CI_STATS["full.catch_rate"]
    assert bootstrap_ci(rs, stat) == bootstrap_ci(rs, stat) == (pytest.approx(0.5), pytest.approx(0.5))


def test_bootstrap_skips_empty_resamples():
    rs = [qr(D1, True, full=pick("caught")), qr(D2, False, full=pick(None))]
    low, high = bootstrap_ci(rs, CI_STATS["full.catch_rate"])
    assert low == pytest.approx(1.0) and high == pytest.approx(1.0)
    assert bootstrap_ci([qr(D1, False, full=pick(None))], CI_STATS["full.catch_rate"]) is None


def test_full_minus_nearest_direction():
    rs = [qr(D1, True, full=pick("caught"), nearest=pick("missed")),
          qr(D2, True, full=pick("caught"), nearest=pick("missed"))]
    assert bootstrap_ci(rs, CI_STATS["full-nearest.catch_rate"]) == (pytest.approx(1.0), pytest.approx(1.0))


def test_evaluate_end_to_end(db_session, add_stop, add_arrival, monkeypatch):
    monkeypatch.setattr(evaluate, "MIN_DAY_ARRIVALS", 1)
    sid = add_stop(1, slots=EVENING_MON)
    add_arrival(sid, NOV9, T(19, 5))
    rep = evaluate.evaluate(db_session, sample=20, start=NOV9, end=NOV9)
    assert rep.questions == 20 and rep.per_day == {NOV9: 20}
    assert set(rep.scores) == set(METHODS)
    assert set(rep.cis) == set(CI_STATS)
    body = evaluate.render(rep, "python -m app.modules.recommendation.evaluate")
    assert "| full |" in body and "| nearest |" in body
    assert "24.1" not in body and "120.6" not in body  # no coordinates


def test_run_cli_without_url_returns_1(monkeypatch):
    monkeypatch.setattr(evaluate, "get_settings", lambda: replace(get_settings(), host_database_url=""))
    assert evaluate.run_cli([]) == 1
