"""ETA module: when will the truck reach a stop? Other modules call this file only.

Status order follows docs/specs/2026-12-07-eta-design.md §4.4. Nothing after `at` is used:
today's arrivals need evidence_at <= at, GPS needs observed_at <= at, history ends before at's date.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from statistics import median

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
# Today's arrivals of the given trucks that were provable by `at`, newest first, with each stop's slot.
CAR_ARRIVALS_SQL = text("""
SELECT a.car, a.stop_id, a.arrived_at, sc.start_time, sc.end_time
FROM stop_arrivals a
JOIN collection_schedules sc
  ON sc.stop_id = a.stop_id AND sc.kind = 'general' AND sc.day_index = ANY(:day_indexes)
WHERE a.car = ANY(:cars) AND a.service_date = :day AND a.evidence_at <= :at AND a.arrived_at >= :since
ORDER BY a.car, a.arrived_at DESC
""")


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


def _shift(b: Baseline, delay: timedelta) -> Baseline:
    return Baseline(b.eta + delay, b.low + delay, b.high + delay, "delay_shift")


def estimate_many(session: Session, stop_ids: list[int], at: datetime, history_before: date | None = None,
                  use_history: bool = True, use_live: bool = True) -> dict[int, EtaEstimate]:
    """Estimates for the visible stops among stop_ids (hidden or unknown ids are left out).
    history_before caps the history cut-off (evaluation); use_history / use_live switch methods off."""
    settings = get_settings()
    at = at.astimezone(TAIPEI)
    day = at.date()
    indexes = day_indexes(day)
    rows = session.execute(STOPS_SQL, {"ids": list(stop_ids), "day_indexes": indexes}).all()
    result = {r.id: EtaEstimate(status=EtaStatus.no_data) for r in rows if r.start_time is None}
    stops = [_Stop(r.id, r.car_licence, r.start_time, r.end_time) for r in rows if r.start_time is not None]
    if not stops:
        return result

    ids = [s.id for s in stops]
    cars = sorted({s.car for s in stops if s.car})
    arrived = set(session.execute(ARRIVED_SQL, {"ids": ids, "day": day, "at": at}).scalars())
    midnight = datetime.combine(day, time(0), TAIPEI)
    last_ping = dict(session.execute(LAST_PING_SQL, {"cars": cars, "midnight": midnight, "at": at}).all())
    max_age = timedelta(minutes=settings.live_gps_max_age_min)

    # Today's arrivals of trucks with fresh GPS; their stops' baselines give each truck's delay.
    car_arrivals: dict[str, list] = {}
    fresh = [c for c, t in last_ping.items() if at - t <= max_age]
    if use_live and fresh:
        since = at - timedelta(minutes=settings.delay_window_min)
        for r in session.execute(CAR_ARRIVALS_SQL, {"cars": fresh, "day": day, "at": at, "since": since,
                                                    "day_indexes": indexes}):
            if len(car_arrivals.setdefault(r.car, [])) < settings.delay_max_records:
                car_arrivals[r.car].append(r)

    before = day if history_before is None else min(day, history_before)
    history_ids = sorted(set(ids) | {r.stop_id for rs in car_arrivals.values() for r in rs})
    history = historical_baselines(session, history_ids, day, before) if use_history else {}

    def baseline_of(stop_id: int, start: time, end: time) -> Baseline:
        return history.get(stop_id) or schedule_baseline(day, start, end)

    delay = {car: timedelta(seconds=median(
        (r.arrived_at - baseline_of(r.stop_id, r.start_time, r.end_time).eta).total_seconds() for r in rs))
        for car, rs in car_arrivals.items()}

    for s in stops:
        sched = (datetime.combine(day, s.start, TAIPEI), datetime.combine(day, s.end, TAIPEI))
        if s.id in arrived:
            result[s.id] = EtaEstimate(status=EtaStatus.passed, scheduled_start=sched[0], scheduled_end=sched[1])
            continue
        baseline = baseline_of(s.id, s.start, s.end)
        last_at = last_ping.get(s.car)
        if s.car in delay:
            baseline = _shift(baseline, delay[s.car])
            status, data_time = EtaStatus.live, last_at
        elif last_at is not None and at - last_at > max_age:
            status, data_time = EtaStatus.stale, last_at
        elif baseline.method == "historical_avg":
            status, data_time = EtaStatus.historical, None
        else:
            status, data_time = EtaStatus.schedule_only, None
        if at > baseline.high:
            result[s.id] = EtaEstimate(status=EtaStatus.passed, scheduled_start=sched[0], scheduled_end=sched[1])
        else:
            result[s.id] = _estimate(baseline, status, sched, data_time)
    return result


def estimate(session: Session, stop_id: int, at: datetime) -> EtaEstimate | None:
    """One stop; None when the stop does not exist or is hidden (no coordinates / suspect)."""
    return estimate_many(session, [stop_id], at).get(stop_id)
