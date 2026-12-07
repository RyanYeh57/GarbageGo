import math
from datetime import date, datetime, time, timedelta

import pytest

from app.api.schemas import EtaEstimate, EtaStatus
from app.core.clock import TAIPEI
from app.modules.eta.evaluate import evaluate, render, score


def T(h, m, day=date(2026, 11, 9)):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TAIPEI)


def answer(eta, low=None, high=None, status=EtaStatus.schedule_only):
    return EtaEstimate(status=status, eta=eta, eta_low=low or eta - timedelta(minutes=30),
                       eta_high=high or eta + timedelta(minutes=30), method="schedule")


def test_score_mae_rmse_coverage():
    actual = T(19, 0)
    s = score([(actual, answer(T(19, 2))), (actual, answer(T(18, 56)))])
    assert (s.asked, s.answered, s.false_passed) == (2, 2, 0)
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
    assert s.mae_min is None and s.rmse_min is None and s.coverage is None


def test_score_ignores_no_eta():
    s = score([(T(19, 0), EtaEstimate(status=EtaStatus.no_data))])
    assert (s.asked, s.answered, s.false_passed) == (1, 0, 0)
    assert s.mae_min is None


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
