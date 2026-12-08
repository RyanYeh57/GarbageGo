from datetime import datetime

from app.api.schemas import EtaEstimate, EtaStatus, GeocodeLevel, StopCandidate, WalkEstimate
from app.core.clock import TAIPEI
from app.modules.recommendation.service import assess, rank, reason_text

BUFFER_S = 180


def t(hh, mm):
    return datetime(2026, 10, 5, hh, mm, tzinfo=TAIPEI)


def stop(stop_id=1, level=GeocodeLevel.exact):
    return StopCandidate(id=stop_id, area="西區", village="測試里", address="測試路1號", lat=24.148, lon=120.6736,
                         geocode_level=level, today_slots=[], distance_m=100)


def eta(status=EtaStatus.schedule_only, low=(18, 44), mid=(19, 0), high=(19, 23)):
    return EtaEstimate(status=status, eta=t(*mid), eta_low=t(*low), eta_high=t(*high))


def walk(duration_s=120, method="valhalla"):
    return WalkEstimate(duration_s=duration_s, distance_m=100, method=method)


def test_assess_slack_uses_eta_low_walk_and_buffer():
    item = assess(stop(), eta(), walk(120), t(18, 0), None, BUFFER_S)
    assert item.slack_s == 44 * 60 - 120 - 180
    assert item.feasible is True


def test_assess_negative_slack_is_infeasible():
    item = assess(stop(), eta(), walk(120), t(18, 43), None, BUFFER_S)
    assert item.slack_s < 0
    assert item.feasible is False


def test_assess_deadline_before_eta_is_infeasible():
    item = assess(stop(), eta(), walk(120), t(18, 0), t(18, 30), BUFFER_S)
    assert item.slack_s > 0
    assert item.feasible is False


def test_assess_deadline_after_eta_is_feasible():
    assert assess(stop(), eta(), walk(120), t(18, 0), t(19, 30), BUFFER_S).feasible is True


def test_risks_follow_status_location_and_walk():
    item = assess(stop(level=GeocodeLevel.approx_nearby_number), eta(EtaStatus.stale), walk(method="fallback"),
                  t(18, 0), None, BUFFER_S)
    assert item.risks == ["gps_stale", "approx_location", "walk_fallback"]


def test_risks_empty_for_live_exact_valhalla():
    assert assess(stop(), eta(EtaStatus.live), walk(), t(18, 0), None, BUFFER_S).risks == []


def test_risks_historical_and_schedule_only():
    assert assess(stop(), eta(EtaStatus.historical), walk(), t(18, 0), None, BUFFER_S).risks == ["historical_only"]
    assert assess(stop(), eta(EtaStatus.schedule_only), walk(), t(18, 0), None, BUFFER_S).risks == ["schedule_only"]


def test_rank_feasible_then_walk_then_freshness_then_id():
    at = t(18, 0)
    infeasible = assess(stop(3), eta(low=(18, 1)), walk(60), at, None, BUFFER_S)
    slow_schedule = assess(stop(5), eta(EtaStatus.schedule_only), walk(300), at, None, BUFFER_S)
    slow_live = assess(stop(9), eta(EtaStatus.live), walk(300), at, None, BUFFER_S)
    fast = assess(stop(7), eta(), walk(200), at, None, BUFFER_S)
    ranked = rank([infeasible, slow_schedule, slow_live, fast])
    assert [i.stop.id for i in ranked] == [7, 9, 5, 3]


def test_reason_text_schedule_only():
    assert reason_text(eta(EtaStatus.schedule_only), walk(240), t(18, 0)) == \
        "走路 4 分鐘，車子預計 19:00 到（只有表定時間），到了大約等 56 分鐘。"


def test_reason_text_sources():
    at = t(18, 0)
    assert "（即時 GPS）" in reason_text(eta(EtaStatus.live), walk(), at)
    assert "（依過去紀錄）" in reason_text(eta(EtaStatus.historical), walk(), at)
    assert "（GPS 已過期）" in reason_text(eta(EtaStatus.stale), walk(), at)
