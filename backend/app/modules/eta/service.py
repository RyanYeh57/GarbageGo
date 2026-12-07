"""ETA module: when will the truck reach a stop? Other modules call this file only.

Status order follows docs/specs/2026-12-07-eta-design.md §4.4. Nothing after `at` is used:
today's arrivals need evidence_at <= at, GPS needs observed_at <= at, history ends before at's date.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.schemas import EtaEstimate, EtaStatus
from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.modules.eta.arrivals import day_indexes
from app.modules.eta.baseline import Baseline, historical_baselines, schedule_baseline
from app.modules.gis.service import VISIBLE

# One row per visible stop; start_time is NULL when the stop has no general slot today.
STOPS_SQL = text(f"""
SELECT s.id, s.car_licence, sc.start_time, sc.end_time
FROM collection_stops s
LEFT JOIN collection_schedules sc
       ON sc.stop_id = s.id AND sc.kind = 'general' AND sc.day_index = ANY(:day_indexes)
WHERE s.id = ANY(:ids) AND {VISIBLE}
""")
ARRIVED_SQL = text("""SELECT DISTINCT stop_id FROM stop_arrivals
    WHERE stop_id = ANY(:ids) AND service_date = :day AND evidence_at <= :at""")
LAST_PING_SQL = text("""SELECT car, max(observed_at) AS last_at FROM vehicle_observations
    WHERE car = ANY(:cars) AND observed_at >= :midnight AND observed_at <= :at GROUP BY car""")


@dataclass(frozen=True)
class _Stop:
    id: int
    car: str | None
    start: time
    end: time


def _estimate(baseline: Baseline, status: EtaStatus, sched: tuple[datetime, datetime],
              data_time: datetime | None = None) -> EtaEstimate:
    return EtaEstimate(status=status, eta=baseline.eta, eta_low=baseline.low, eta_high=baseline.high,
                       data_time=data_time, scheduled_start=sched[0], scheduled_end=sched[1],
                       method=baseline.method)


def estimate_many(session: Session, stop_ids: list[int], at: datetime, history_before: date | None = None,
                  use_history: bool = True, use_live: bool = True) -> dict[int, EtaEstimate]:
    """Estimates for the visible stops among stop_ids (hidden or unknown ids are left out).
    history_before caps the history cut-off (evaluation); use_history / use_live switch methods off."""
    settings = get_settings()
    at = at.astimezone(TAIPEI)
    day = at.date()
    rows = session.execute(STOPS_SQL, {"ids": list(stop_ids), "day_indexes": day_indexes(day)}).all()
    result = {r.id: EtaEstimate(status=EtaStatus.no_data) for r in rows if r.start_time is None}
    stops = [_Stop(r.id, r.car_licence, r.start_time, r.end_time) for r in rows if r.start_time is not None]
    if not stops:
        return result

    ids = [s.id for s in stops]
    cars = sorted({s.car for s in stops if s.car})
    arrived = set(session.execute(ARRIVED_SQL, {"ids": ids, "day": day, "at": at}).scalars())
    midnight = datetime.combine(day, time(0), TAIPEI)
    last_ping = dict(session.execute(LAST_PING_SQL, {"cars": cars, "midnight": midnight, "at": at}).all())
    before = day if history_before is None else min(day, history_before)
    history = historical_baselines(session, ids, day, before) if use_history else {}
    max_age = timedelta(minutes=settings.live_gps_max_age_min)

    for s in stops:
        sched = (datetime.combine(day, s.start, TAIPEI), datetime.combine(day, s.end, TAIPEI))
        if s.id in arrived:
            result[s.id] = EtaEstimate(status=EtaStatus.passed, scheduled_start=sched[0], scheduled_end=sched[1])
            continue
        baseline = history.get(s.id) or schedule_baseline(day, s.start, s.end)
        last_at = last_ping.get(s.car)
        if at > baseline.high:
            status, data_time = EtaStatus.passed, None
        elif last_at is not None and at - last_at > max_age:
            status, data_time = EtaStatus.stale, last_at
        elif baseline.method == "historical_avg":
            status, data_time = EtaStatus.historical, None
        else:
            status, data_time = EtaStatus.schedule_only, None
        if status == EtaStatus.passed:
            result[s.id] = EtaEstimate(status=status, scheduled_start=sched[0], scheduled_end=sched[1])
        else:
            result[s.id] = _estimate(baseline, status, sched, data_time)
    return result


def estimate(session: Session, stop_id: int, at: datetime) -> EtaEstimate | None:
    """One stop; None when the stop does not exist or is hidden (no coordinates / suspect)."""
    return estimate_many(session, [stop_id], at).get(stop_id)
