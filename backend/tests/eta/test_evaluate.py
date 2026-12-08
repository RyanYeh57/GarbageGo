import math
from datetime import date, datetime, time, timedelta

import pytest

from app.api.schemas import EtaEstimate, EtaStatus
from app.core.config import get_settings
from app.core.clock import TAIPEI
from app.modules.eta.charts import by_lead_svg, error_cdf_svg
from app.modules.eta.evaluate import Answer, evaluate, render, score, split_by_day


def T(h, m, day=date(2026, 11, 9)):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TAIPEI)


def answer(eta, low=None, high=None, status=EtaStatus.schedule_only):
    return EtaEstimate(status=status, eta=eta, eta_low=low or eta - timedelta(minutes=30),
                       eta_high=high or eta + timedelta(minutes=30), method="schedule")


def test_score_mae_rmse_coverage():
    actual = T(19, 0)
    s = score([(actual, answer(T(19, 2))), (actual, answer(T(18, 56)))])
    assert (s.asked, s.answered, s.false_passed) == (2, 2, 0)
    assert s.maybe == 0
    assert s.mae_min == pytest.approx(3)
    assert s.rmse_min == pytest.approx(math.sqrt(10))
    assert s.coverage == pytest.approx(1.0)


def test_score_coverage_counts_outside_range():
    actual = T(19, 0)
    s = score([(actual, answer(T(19, 2))), (actual, answer(T(19, 20), low=T(19, 10), high=T(19, 30)))])
    assert s.coverage == pytest.approx(0.5)


def test_score_counts_false_passed_separately():
    s = score([(T(19, 0), EtaEstimate(status=EtaStatus.passed))])
    assert (s.asked, s.answered, s.false_passed) == (1, 0, 1)
    assert s.maybe == 0
    assert s.mae_min is None and s.rmse_min is None and s.coverage is None


def test_score_ignores_no_eta():
    s = score([(T(19, 0), EtaEstimate(status=EtaStatus.no_data))])
    assert (s.asked, s.answered, s.false_passed) == (1, 0, 0)
    assert s.maybe == 0
    assert s.mae_min is None


def test_score_counts_maybe_separately():
    s = score([(T(19, 0), EtaEstimate(status=EtaStatus.maybe_passed, eta=T(19, 0), eta_low=T(18, 50),
                                      eta_high=T(19, 10)))])
    assert (s.asked, s.answered, s.false_passed, s.maybe) == (1, 0, 0, 1)


def test_evaluate_end_to_end(db_session, add_stop, add_arrival):
    monday = date(2026, 11, 9)  # test period
    sid = add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])
    for days_back, minute in ((14, 0), (21, 10), (28, 20)):  # development-period history: mean 19:10
        d = monday - timedelta(days=days_back)
        add_arrival(sid, d, T(19, minute, d))
    add_arrival(sid, date(2026, 11, 2), T(19, 0, date(2026, 11, 2)))  # 11-02 also development
    add_arrival(sid, monday, T(19, 5))  # the answer

    result = evaluate(db_session)
    assert result.questions == 1
    assert result.per_day == {monday: 1}
    assert result.scores[("schedule", 10)].mae_min == pytest.approx(5)  # 19:00 vs 19:05
    assert result.scores[("history", 10)].mae_min == pytest.approx(abs(5 - 7.5))  # 4 records: mean 19:07:30
    assert result.common[("history", 60)].answered == 1
    assert result.statuses[("history", 30)] == {"historical": 1}
    assert "| schedule |" in render(result, "python -m app.modules.eta.evaluate")
    assert result.errors[("schedule", 10)] == [pytest.approx(-5)]  # signed eta - actual, common subset
    for svg in (error_cdf_svg(result), by_lead_svg(result)):
        assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
        assert all(name in svg for name in ("schedule", "history", "full"))
    assert error_cdf_svg(result).count("<polyline") == 9  # 3 methods x 3 leads


def test_evaluate_counts_early_in_radius_pass_as_false_passed(db_session, add_stop, add_arrival, add_ping):
    # A live system sees the 18:50 pass (~78 m) first, although the closest pass of the day is 19:05.
    monday = date(2026, 11, 9)
    sid = add_stop(1, dlat=0, slots=[(1, "general", time(19, 0), time(19, 0))])
    add_ping("KED-0001", 0.0007, T(18, 50))
    add_ping("KED-0001", 0, T(19, 5))
    add_arrival(sid, monday, T(19, 5))  # backfilled answer
    result = evaluate(db_session)
    assert result.scores[("schedule", 10)].false_passed == 1  # asked at 18:55
    assert result.scores[("schedule", 60)].false_passed == 0  # asked at 18:05


def test_evaluate_counts_missed_after_arrival(db_session, add_stop, add_arrival):
    # No GPS at all: only the schedule can say passed (at > eta_high = slot end + schedule_offset_high_min).
    monday = date(2026, 11, 9)
    sid = add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])
    eta_high = T(19, 0) + timedelta(minutes=get_settings().schedule_offset_high_min)
    add_arrival(sid, monday, eta_high - timedelta(minutes=15))
    result = evaluate(db_session)
    assert result.missed[("schedule", 10)] == 1  # asked 5 min before eta_high -> still an ETA
    # Asked 15 min after eta_high (19:24): past eta_high and before 19:45, so the reply is maybe_passed.
    assert result.missed[("schedule", 30)] == 0
    assert result.missed_maybe[("schedule", 30)] == 1
    assert "漏報已過" in render(result, "python -m app.modules.eta.evaluate")


def test_evaluate_counts_maybe_before_arrival(db_session, add_stop, add_arrival):
    # No GPS, no history: eta_high = 19:09, slot end + arrival_pass_after_min = 19:45.
    monday = date(2026, 11, 9)
    sid = add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])
    add_arrival(sid, monday, T(19, 25))
    result = evaluate(db_session)
    assert result.scores[("schedule", 10)].maybe == 1  # asked at 19:15
    assert result.scores[("schedule", 10)].false_passed == 0
    assert result.missed_maybe[("schedule", 10)] == 1  # asked at 19:35
    assert result.missed[("schedule", 30)] == 0  # asked at 19:55 -> passed
    assert result.missed_maybe[("schedule", 30)] == 0


def test_evaluate_date_range(db_session, add_stop, add_arrival):
    sid = add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])
    for d in (date(2026, 10, 26), date(2026, 11, 2), date(2026, 11, 9)):
        add_arrival(sid, d, T(19, 5, d))  # two answers in the development range, one in the test period
    for d in (date(2026, 10, 5), date(2026, 10, 12), date(2026, 10, 19)):
        add_arrival(sid, d, T(19, 0, d))  # history before start: mean 19:00
    result = evaluate(db_session, start=date(2026, 10, 24), end=date(2026, 11, 6))
    assert result.per_day == {date(2026, 10, 26): 1, date(2026, 11, 2): 1}
    assert result.statuses[("history", 30)] == {"historical": 2}
    # History stops at start: the 10-26 answer (19:05) must not feed the 11-02 question, so both questions
    # see mean 19:00 (error 5 min). With a later cut the 11-02 mean would be 19:01:15 (MAE 4.375).
    assert result.scores[("history", 30)].mae_min == pytest.approx(5)


def test_evaluate_seen_pass_is_not_missed(db_session, add_stop, add_arrival, add_ping):
    monday = date(2026, 11, 9)
    sid = add_stop(1, dlat=0, slots=[(1, "general", time(19, 0), time(19, 0))])
    add_ping("KED-0001", -0.002, T(19, 0))
    add_ping("KED-0001", 0.002, T(19, 10))  # pass at 19:05, seen at 19:10
    add_arrival(sid, monday, T(19, 5))
    result = evaluate(db_session)
    assert result.missed[("schedule", 10)] == 0


def test_split_by_day_keeps_days_whole_and_balanced():
    d1, d2, d3 = date(2026, 11, 9), date(2026, 11, 10), date(2026, 11, 12)
    answers = [Answer(i, T(19, 0, d), d) for i, d in enumerate([d1] * 4 + [d2] * 3 + [d3] * 2)]
    chunks = split_by_day(answers, 2)
    assert sorted(a.stop_id for c in chunks for a in c) == list(range(9))
    assert sum(len({a.service_date for a in c}) for c in chunks) == 3  # each day in exactly one chunk
    assert sorted(len(c) for c in chunks) == [4, 5]  # d1 alone; d2 + d3 together
    assert split_by_day(answers, 8) == split_by_day(answers, 3)  # never more chunks than days
