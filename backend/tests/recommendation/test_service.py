from datetime import date, datetime, time

import pytest

from app.api.schemas import EtaStatus
from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.modules.gis import service as gis
from app.modules.gis import valhalla
from app.modules.recommendation.service import EtaOptions, recommend
from tests.conftest import USER

MONDAY = date(2026, 10, 5)  # day_index 1
NOV9 = date(2026, 11, 9)  # Monday, day_index 1
EVENING = [(1, "general", time(19, 0), time(19, 0))]


def at(hh, mm, day=MONDAY):
    return datetime.combine(day, time(hh, mm), TAIPEI)


@pytest.fixture
def matrix_calls(monkeypatch):
    """Offline Valhalla: every stop is a 120 s / 100 m walk. Records the targets of each call."""
    calls = []

    def fake(origin, targets, client=None):
        calls.append(targets)
        return [(120, 100)] * len(targets)

    monkeypatch.setattr(valhalla, "matrix", fake)
    return calls


def run(session, when, **kw):
    return recommend(session, USER[0], USER[1], when, **kw)


def test_recommend_primary_and_alternatives(db_session, add_stop, matrix_calls):
    for n in range(1, 5):
        add_stop(n, dlat=0.001 * n, slots=EVENING)
    r = run(db_session, at(18, 0))
    assert r.primary is not None
    assert len(r.alternatives) == 2
    eta_low_min = 60 + get_settings().schedule_offset_low_min  # minutes after 18:00 (slot 19:00)
    assert r.primary.slack_s == eta_low_min * 60 - 120 - 180
    assert r.primary.reason.startswith("走路")
    assert r.alternatives[0].reason.startswith("備案：")
    assert r.message is None


def test_recommend_single_feasible_has_no_alternatives(db_session, add_stop, matrix_calls):
    add_stop(1, slots=EVENING)
    r = run(db_session, at(18, 0))
    assert r.primary is not None
    assert r.alternatives == []


def test_recommend_all_infeasible_has_message(db_session, add_stop, matrix_calls):
    add_stop(1, slots=EVENING)
    r = run(db_session, at(18, 50))
    assert r.primary is None
    assert r.alternatives == []
    assert r.message == "附近 500 公尺內目前沒有確定趕得上的收運點。"


def test_recommend_no_general_stop_today(db_session, add_stop, matrix_calls):
    add_stop(1, slots=[(2, "general", time(19, 0), time(19, 0))])
    r = run(db_session, at(18, 0))
    assert r.primary is None
    assert r.message == "附近 500 公尺內今天沒有收一般垃圾的點。"
    assert matrix_calls == []


def test_recommend_holiday_skips_walk(db_session, add_stop, matrix_calls):
    add_stop(1, slots=[(6, "general", time(19, 0), time(19, 0))])
    r = run(db_session, at(18, 0, day=date(2026, 10, 10)))  # National Day, a Saturday
    assert r.primary is None
    assert r.message == "今天是國定假日，停止沿街收運，請查環保局國定假日定點班表"
    assert matrix_calls == []


def test_recommend_walks_only_nearest_targets(db_session, add_stop, matrix_calls):
    for n in range(1, 13):
        add_stop(n, dlat=0.0003 * n, slots=EVENING)
    run(db_session, at(18, 0))
    assert len(matrix_calls) == 1 and len(matrix_calls[0]) == 10


def test_recommend_excludes_passed(db_session, add_stop, add_arrival, matrix_calls):
    passed = add_stop(1, slots=EVENING)
    open_ = add_stop(2, dlat=0.002, slots=EVENING)
    add_arrival(passed, MONDAY, at(17, 50))
    r = run(db_session, at(18, 0))
    ids = [i.stop.id for i in [r.primary, *r.alternatives] if i]
    assert ids == [open_]


def test_recommend_excludes_maybe_passed(db_session, add_stop, matrix_calls):
    add_stop(1, slots=EVENING)  # near, but at 19:15 it is past eta_high: maybe_passed
    later = add_stop(2, dlat=0.002, slots=[(1, "general", time(19, 30), time(19, 30))])
    r = run(db_session, at(19, 15))
    ids = [i.stop.id for i in [r.primary, *r.alternatives] if i]
    assert ids == [later]


def test_recommend_deadline_passes_through(db_session, add_stop, matrix_calls):
    add_stop(1, slots=EVENING)
    r = run(db_session, at(18, 0), deadline=at(18, 30))
    assert r.primary is None
    assert r.message == "附近 500 公尺內目前沒有確定趕得上的收運點。"


def test_recommend_skips_stops_that_cannot_make_it_before_walking(db_session, add_stop, matrix_calls):
    # The nearest 10 are collected after the deadline; the 11th is in time. It must still be found.
    for n in range(1, 11):
        add_stop(n, dlat=0.0003 * n, slots=[(1, "general", time(19, 30), time(19, 30))])
    in_time = add_stop(11, dlat=0.0033, slots=[(1, "general", time(18, 45), time(18, 45))])
    r = run(db_session, at(18, 0), deadline=at(19, 0))
    assert r.primary is not None and r.primary.stop.id == in_time
    assert len(matrix_calls[0]) == 1


def test_recommend_walk_fn_skips_valhalla(db_session, add_stop, matrix_calls):
    add_stop(1, slots=EVENING)
    r = run(db_session, at(18, 0), walk_fn=gis.straight_walk)
    assert matrix_calls == []
    assert r.primary.walk.method == "fallback"


def test_recommend_eta_options_switch_history_off(db_session, add_stop, add_arrival, matrix_calls):
    sid = add_stop(1, slots=EVENING)
    for d in (date(2026, 10, 19), date(2026, 10, 26), date(2026, 11, 2)):
        add_arrival(sid, d, datetime.combine(d, time(19, 10), TAIPEI))
    assert run(db_session, at(18, 0, NOV9)).primary.eta.status == EtaStatus.historical
    off = run(db_session, at(18, 0, NOV9), eta_options=EtaOptions(use_history=False, use_live=False))
    assert off.primary.eta.status == EtaStatus.schedule_only


AFTERNOON = [(1, "general", time(15, 15), time(15, 15))]
LATE = [(1, "general", time(19, 30), time(19, 30))]


def test_recommend_depart_skips_stops_before_departure(db_session, add_stop, matrix_calls):
    add_stop(1, dlat=0.001, slots=AFTERNOON)
    late = add_stop(2, dlat=0.003, slots=LATE)
    r = run(db_session, at(9, 0), depart=at(19, 0))
    assert r.primary.stop.id == late
    assert r.alternatives == []


def test_recommend_without_depart_picks_nearest(db_session, add_stop, matrix_calls):
    near = add_stop(1, dlat=0.001, slots=AFTERNOON)
    add_stop(2, dlat=0.003, slots=LATE)
    assert run(db_session, at(9, 0)).primary.stop.id == near


def test_recommend_depart_slack_and_wait_count_from_departure(db_session, add_stop, matrix_calls):
    add_stop(1, slots=LATE)
    r = run(db_session, at(9, 0), depart=at(19, 0))
    eta_low_min = 30 + get_settings().schedule_offset_low_min  # minutes after 19:00
    assert r.primary.slack_s == eta_low_min * 60 - 120 - 180
    assert "大約等 28 分鐘" in r.primary.reason  # 19:30 - 19:00 - 2 min walk


def test_recommend_depart_before_now_is_same_as_now(db_session, add_stop, matrix_calls):
    add_stop(1, slots=EVENING)
    assert run(db_session, at(18, 0), depart=at(17, 0)) == run(db_session, at(18, 0))


def test_recommend_depart_with_deadline(db_session, add_stop, matrix_calls):
    ok = add_stop(1, dlat=0.001, slots=LATE)
    add_stop(2, dlat=0.002, slots=[(1, "general", time(20, 30), time(20, 30))])
    r = run(db_session, at(9, 0), depart=at(19, 0), deadline=at(20, 0))
    assert r.primary.stop.id == ok
    assert r.alternatives == []


def test_recommend_deadline_before_depart_has_message(db_session, add_stop, matrix_calls):
    add_stop(1, slots=LATE)
    r = run(db_session, at(9, 0), depart=at(19, 0), deadline=at(18, 0))
    assert r.primary is None
    assert r.message == "19:00 出發，附近 500 公尺內沒有確定趕得上的收運點。"


def test_recommend_depart_after_all_trucks_has_message(db_session, add_stop, matrix_calls):
    add_stop(1, slots=AFTERNOON)
    r = run(db_session, at(9, 0), depart=at(19, 0))
    assert r.primary is None
    assert r.message == "19:00 出發，附近 500 公尺內沒有確定趕得上的收運點。"


def test_recommend_depart_reaches_past_ten_early_stops(db_session, add_stop, matrix_calls):
    for n in range(1, 11):
        add_stop(n, dlat=0.0003 * n, slots=AFTERNOON)
    late = add_stop(11, dlat=0.0033, slots=LATE)
    r = run(db_session, at(9, 0), depart=at(19, 0))
    assert r.primary.stop.id == late
    assert len(matrix_calls[0]) == 1


def test_recommend_depart_on_holiday_keeps_holiday_message(db_session, add_stop, matrix_calls):
    holiday = date(2026, 10, 10)  # National Day, a Saturday (day_index 6)
    add_stop(1, slots=[(6, "general", time(19, 30), time(19, 30))])
    r = run(db_session, at(9, 0, day=holiday), depart=at(19, 0, day=holiday))
    assert r.primary is None
    assert r.message == "今天是國定假日，停止沿街收運，請查環保局國定假日定點班表"


def test_recommend_depart_none_feasible_message_names_departure(db_session, add_stop, matrix_calls):
    add_stop(1, slots=AFTERNOON)
    r = run(db_session, at(9, 0), depart=at(19, 0))
    assert r.message == "19:00 出發，附近 500 公尺內沒有確定趕得上的收運點。"
