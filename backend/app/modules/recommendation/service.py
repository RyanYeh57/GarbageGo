"""Recommendation module: which nearby stop to walk to (docs/specs/2026-12-08-recommendation-design.md).
Calls the gis and eta services only; no SQL here."""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.api.schemas import (
    EtaEstimate, EtaStatus, GeocodeLevel, RecommendationItem, RecommendationResponse, Risk, StopCandidate,
    WalkEstimate,
)
from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.modules.eta import service as eta_service
from app.modules.gis import service as gis

HOLIDAY_MESSAGE = "今天是國定假日，停止沿街收運，請查環保局國定假日定點班表"  # backend-architecture.md §1
NO_STOPS_MESSAGE = "附近 {radius_m} 公尺內今天沒有收一般垃圾的點。"
NONE_FEASIBLE_MESSAGE = "附近 {radius_m} 公尺內目前沒有確定趕得上的收運點。"
NONE_FEASIBLE_DEPART_MESSAGE = "{depart:%H:%M} 出發，附近 {radius_m} 公尺內沒有確定趕得上的收運點。"
LATEST_DEPART_MESSAGE = "最晚 {latest:%H:%M} 出發，可以趕上{address}（車預計 {eta:%H:%M} 到）。"

# Fresher data first when walking times tie (spec §5).
STATUS_ORDER = {EtaStatus.live: 0, EtaStatus.stale: 1, EtaStatus.historical: 2, EtaStatus.schedule_only: 3}
STATUS_RISK: dict[EtaStatus, Risk] = {
    EtaStatus.stale: "gps_stale", EtaStatus.historical: "historical_only", EtaStatus.schedule_only: "schedule_only",
}
SOURCE_TEXT = {
    EtaStatus.live: "即時 GPS", EtaStatus.historical: "依過去紀錄",
    EtaStatus.schedule_only: "只有表定時間", EtaStatus.stale: "GPS 已過期",
}

WalkFn = Callable[[tuple[float, float], dict[int, tuple[float, float]]], dict[int, WalkEstimate]]


@dataclass(frozen=True)
class EtaOptions:
    """Passed as-is to eta_service.estimate_many; the defaults are the live API's behaviour.
    The catch-rate evaluation switches methods off and re-detects today's arrivals."""
    history_before: date | None = None
    use_history: bool = True
    use_live: bool = True
    redetect_today: bool = False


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


def _slack_s(eta: EtaEstimate, at: datetime, walk_s: int, buffer_s: int) -> int:
    return int((eta.eta_low - at).total_seconds()) - walk_s - buffer_s


def _in_time(eta: EtaEstimate, slack_s: int, deadline: datetime | None) -> bool:
    return slack_s >= 0 and (deadline is None or eta.eta <= deadline)


def assess(stop: StopCandidate, eta: EtaEstimate, walk: WalkEstimate, at: datetime, deadline: datetime | None,
           buffer_s: int) -> RecommendationItem:
    """Slack, feasibility, risks and reason for one stop. eta must not be passed / maybe_passed / no_data."""
    slack_s = _slack_s(eta, at, walk.duration_s, buffer_s)
    return RecommendationItem(stop=stop, walk=walk, eta=eta, slack_s=slack_s, feasible=_in_time(eta, slack_s, deadline),
                              risks=_risks(stop, eta, walk), reason=reason_text(eta, walk, at))


def rank(items: list[RecommendationItem]) -> list[RecommendationItem]:
    """Feasible first, then shorter walk, then fresher data, then stop id (stable output)."""
    return sorted(items, key=lambda i: (not i.feasible, i.walk.duration_s, STATUS_ORDER[i.eta.status], i.stop.id))


def _empty(at: datetime, message: str) -> RecommendationResponse:
    return RecommendationResponse(at=at, primary=None, alternatives=[], message=message)


def _open_stops(stops: list[StopCandidate], etas: dict[int, EtaEstimate], start: datetime,
                deadline: datetime | None, buffer_s: int) -> list[StopCandidate]:
    """Stops still in time from `start` with a zero-second walk, nearest first."""
    return [s for s in stops if s.id in etas and etas[s.id].status in STATUS_ORDER
            and _in_time(etas[s.id], _slack_s(etas[s.id], start, 0, buffer_s), deadline)]


def _latest_departure(lat: float, lon: float, at: datetime, start: datetime, deadline: datetime | None,
                      stops: list[StopCandidate], etas: dict[int, EtaEstimate], walks: dict[int, WalkEstimate],
                      walk_fn: WalkFn) -> tuple[datetime, StopCandidate, EtaEstimate] | None:
    """The latest departure, from now on but before `start`, that still makes one stop
    (docs/specs/2026-12-18-latest-depart-design.md §4). Reuses walks already fetched."""
    settings = get_settings()
    # Latest trucks first (ties stay nearest first): the cap must not crowd out the late ones.
    open_now = sorted(_open_stops(stops, etas, at, deadline, settings.recommend_buffer_s),
                      key=lambda s: -etas[s.id].eta_low.timestamp())
    picked = open_now[:settings.recommend_max_walk_targets]
    missing = {s.id: (s.lat, s.lon) for s in picked if s.id not in walks}
    all_walks = {**walks, **(walk_fn((lat, lon), missing) if missing else {})}
    options = []
    for s in picked:
        eta, walk = etas[s.id], all_walks[s.id]
        latest = eta.eta_low - timedelta(seconds=walk.duration_s + settings.recommend_buffer_s)
        if at <= latest < start:
            options.append((latest, s, eta, walk))
    if not options:
        return None
    latest, stop, eta, _ = min(options, key=lambda o: (-o[0].timestamp(), o[3].duration_s,
                                                       STATUS_ORDER[o[2].status], o[1].id))
    return latest, stop, eta


def recommend(session: Session, lat: float, lon: float, at: datetime, deadline: datetime | None = None,
              radius_m: int = 500, eta_options: EtaOptions = EtaOptions(),
              walk_fn: WalkFn | None = None, depart: datetime | None = None) -> RecommendationResponse:
    """Primary stop + up to 2 backups, all feasible; a message instead when none is (spec §4).
    walk_fn defaults to gis.walk_times (Valhalla, straight-line fallback).
    depart: when the user leaves (today); feasibility counts from it instead of `at`, ETAs are still
    estimated at `at` (docs/specs/2026-12-18-chat-depart-time-design.md §4.2)."""
    settings = get_settings()
    start = at if depart is None else max(at, depart)
    if at.astimezone(TAIPEI).date() in settings.national_holidays:
        return _empty(at, HOLIDAY_MESSAGE)
    stops = gis.find_nearby_stops(session, lat=lat, lon=lon, radius_m=radius_m, at=at)
    etas = eta_service.estimate_many(session, [s.id for s in stops], at, history_before=eta_options.history_before,
                                     use_history=eta_options.use_history, use_live=eta_options.use_live,
                                     redetect_today=eta_options.redetect_today)
    if all(e.status is EtaStatus.no_data for e in etas.values()):
        return _empty(at, NO_STOPS_MESSAGE.format(radius_m=radius_m))
    # Drop stops that are too late even with a zero-second walk before picking the nearest few,
    # so a reachable stop further out is not crowded out by unreachable near ones.
    open_stops = _open_stops(stops, etas, start, deadline, settings.recommend_buffer_s)
    picked = open_stops[:settings.recommend_max_walk_targets]  # stops come nearest first
    walk_fn = walk_fn or gis.walk_times
    walks = walk_fn((lat, lon), {s.id: (s.lat, s.lon) for s in picked})
    items = [assess(s, etas[s.id], walks[s.id], start, deadline, settings.recommend_buffer_s) for s in picked]
    feasible = [i for i in rank(items) if i.feasible]
    if not feasible:
        if start == at:
            return _empty(at, NONE_FEASIBLE_MESSAGE.format(radius_m=radius_m))
        message = NONE_FEASIBLE_DEPART_MESSAGE.format(depart=start.astimezone(TAIPEI), radius_m=radius_m)
        hit = _latest_departure(lat, lon, at, start, deadline, stops, etas, walks, walk_fn)
        if hit:
            latest, stop, eta = hit
            message += LATEST_DEPART_MESSAGE.format(latest=latest.astimezone(TAIPEI), address=stop.address,
                                                    eta=eta.eta.astimezone(TAIPEI))
        return _empty(at, message)
    backups = [i.model_copy(update={"reason": "備案：" + i.reason}) for i in feasible[1:3]]
    return RecommendationResponse(at=at, primary=feasible[0], alternatives=backups)
