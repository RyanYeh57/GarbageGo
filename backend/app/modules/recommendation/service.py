"""Recommendation module: which nearby stop to walk to (docs/specs/2026-12-08-recommendation-design.md).
Calls the gis and eta services only; no SQL here."""
from datetime import datetime

from app.api.schemas import EtaEstimate, EtaStatus, GeocodeLevel, RecommendationItem, Risk, StopCandidate, WalkEstimate
from app.core.clock import TAIPEI

# Fresher data first when walking times tie (spec §5).
STATUS_ORDER = {EtaStatus.live: 0, EtaStatus.stale: 1, EtaStatus.historical: 2, EtaStatus.schedule_only: 3}
STATUS_RISK: dict[EtaStatus, Risk] = {
    EtaStatus.stale: "gps_stale", EtaStatus.historical: "historical_only", EtaStatus.schedule_only: "schedule_only",
}
SOURCE_TEXT = {
    EtaStatus.live: "即時 GPS", EtaStatus.historical: "依過去紀錄",
    EtaStatus.schedule_only: "只有表定時間", EtaStatus.stale: "GPS 已過期",
}


def _risks(stop: StopCandidate, eta: EtaEstimate, walk: WalkEstimate) -> list[Risk]:
    """Fixed order: data status, then stop location, then walking estimate."""
    risks: list[Risk] = [STATUS_RISK[eta.status]] if eta.status in STATUS_RISK else []
    if stop.geocode_level is not GeocodeLevel.exact:
        risks.append("approx_location")
    if walk.method == "fallback":
        risks.append("walk_fallback")
    return risks


def reason_text(eta: EtaEstimate, walk: WalkEstimate, at: datetime) -> str:
    walk_min = max(1, round(walk.duration_s / 60))
    wait_min = max(0, round(((eta.eta - at).total_seconds() - walk.duration_s) / 60))
    return (f"走路 {walk_min} 分鐘，車子預計 {eta.eta.astimezone(TAIPEI):%H:%M} 到"
            f"（{SOURCE_TEXT[eta.status]}），到了大約等 {wait_min} 分鐘。")


def assess(stop: StopCandidate, eta: EtaEstimate, walk: WalkEstimate, at: datetime, deadline: datetime | None,
           buffer_s: int) -> RecommendationItem:
    """Slack, feasibility, risks and reason for one stop. eta must not be passed / no_data."""
    slack_s = int((eta.eta_low - at).total_seconds()) - walk.duration_s - buffer_s
    feasible = slack_s >= 0 and (deadline is None or eta.eta <= deadline)
    return RecommendationItem(stop=stop, walk=walk, eta=eta, slack_s=slack_s, feasible=feasible,
                              risks=_risks(stop, eta, walk), reason=reason_text(eta, walk, at))


def rank(items: list[RecommendationItem]) -> list[RecommendationItem]:
    """Feasible first, then shorter walk, then fresher data, then stop id (stable output)."""
    return sorted(items, key=lambda i: (not i.feasible, i.walk.duration_s, STATUS_ORDER[i.eta.status], i.stop.id))
