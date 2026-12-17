"""ETA module: when will the truck reach a stop? Other modules call this file only.

Status order follows docs/specs/2026-12-07-eta-design.md §4.4. Nothing after `at` is used:
today's arrivals need evidence_at <= at, GPS needs observed_at <= at, history ends before at's date.
Evaluation passes redetect_today=True: today's arrivals are then re-detected from GPS up to `at`,
as a live worker would have recorded them, instead of read from the full-day backfill.
maybe_passed rules: docs/specs/2026-12-08-eta-maybe-passed-design.md §5.2.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from statistics import median
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.schemas import ArrivalSource, DayArrival, EtaEstimate, EtaStatus
from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.modules.eta.arrivals import day_indexes, detect_as_of
from app.modules.eta.baseline import Baseline, habit_stops, historical_baselines, schedule_baseline
from app.modules.gis.service import VISIBLE

# One row per visible stop; start_time is NULL when the stop has no general slot today.
STOPS_SQL = text(f"""
SELECT s.id, s.car_licence, sc.start_time, sc.end_time
FROM collection_stops s
LEFT JOIN collection_schedules sc
       ON sc.stop_id = s.id AND sc.kind = 'general' AND sc.day_index = ANY(:day_indexes)
WHERE s.id = ANY(:ids) AND {VISIBLE}
""")
LAST_PING_SQL = text("""SELECT car, max(observed_at) AS last_at FROM vehicle_observations
    WHERE car = ANY(:cars) AND observed_at >= :midnight AND observed_at <= :at GROUP BY car""")
# Today's arrivals provable by `at` at the given stops or by the given trucks, with each stop's slot.
TODAY_SQL = text("""
SELECT a.stop_id, a.car, a.arrived_at, sc.start_time, sc.end_time
FROM stop_arrivals a
JOIN collection_schedules sc
  ON sc.stop_id = a.stop_id AND sc.kind = 'general' AND sc.day_index = ANY(:day_indexes)
WHERE a.service_date = :day AND a.evidence_at <= :at AND (a.stop_id = ANY(:ids) OR a.car = ANY(:cars))
""")


@dataclass(frozen=True)
class _Stop:
    id: int
    car: str | None
    start: time
    end: time


def _estimate(baseline: Baseline, status: EtaStatus, sched: tuple[datetime, datetime],
              data_time: datetime | None = None, seen_at: datetime | None = None) -> EtaEstimate:
    return EtaEstimate(status=status, eta=baseline.eta, eta_low=baseline.low, eta_high=baseline.high,
                       data_time=data_time, scheduled_start=sched[0], scheduled_end=sched[1],
                       method=baseline.method, seen_at=seen_at)


def _shift(b: Baseline, delay: timedelta) -> Baseline:
    return Baseline(b.eta + delay, b.low + delay, b.high + delay, "delay_shift")


def _early_habit_pass(r, habit: set[int], day: date) -> bool:
    """r is at a habit stop and more than habit_hold_min before the slot start: maybe a pass, not the collection."""
    hold = timedelta(minutes=get_settings().habit_hold_min)
    return r.stop_id in habit and r.arrived_at < datetime.combine(day, r.start_time, TAIPEI) - hold


def _held(r, habit: set[int], day: date, at: datetime) -> bool:
    """Today's pass r is not proof (spec §5.2 step 1): a habit stop, passed more than habit_hold_min
    before the slot start, and `at` is still within slot end + arrival_pass_after_min."""
    s = get_settings()
    return (_early_habit_pass(r, habit, day)
            and at <= datetime.combine(day, r.end_time, TAIPEI) + timedelta(minutes=s.arrival_pass_after_min))


def estimate_many(session: Session, stop_ids: list[int], at: datetime, history_before: date | None = None,
                  use_history: bool = True, use_live: bool = True,
                  redetect_today: bool = False) -> dict[int, EtaEstimate]:
    """Estimates for the visible stops among stop_ids (hidden or unknown ids are left out).
    history_before caps the history cut-off and use_history / use_live switch methods off (evaluation);
    redetect_today re-detects today's arrivals from GPS up to `at` (see module docstring)."""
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
    midnight = datetime.combine(day, time(0), TAIPEI)
    last_ping = dict(session.execute(LAST_PING_SQL, {"cars": cars, "midnight": midnight, "at": at}).all())
    max_age = timedelta(minutes=settings.live_gps_max_age_min)

    fresh = sorted(c for c, t in last_ping.items() if at - t <= max_age) if use_live else []

    # Today's arrivals at these stops (-> passed) and of trucks with fresh GPS (-> each truck's delay).
    if redetect_today:
        today = detect_as_of(session, day, at, ids, fresh)
    else:
        today = session.execute(TODAY_SQL, {"day": day, "at": at, "ids": ids, "cars": fresh,
                                            "day_indexes": indexes}).all()
    before = day if history_before is None else min(day, history_before)
    # Habit is history: the schedule-only evaluation config must not use it (spec §5.2.1).
    habit = habit_stops(session, sorted(set(ids) | {r.stop_id for r in today}), before) if use_history else set()
    held_rows = {r for r in today if _held(r, habit, day, at)}
    id_set = set(ids)
    arrived = {r.stop_id for r in today if r.stop_id in id_set and r not in held_rows}
    # A held pass is not proof: the stop may still be collected, so `seen_at` reports it (spec §5.2 step 1).
    held = {r.stop_id: r.arrived_at for r in held_rows if r.stop_id in id_set and r.stop_id not in arrived}
    since = at - timedelta(minutes=settings.delay_window_min)
    car_arrivals: dict[str, list] = {}
    for r in sorted(today, key=lambda r: r.arrived_at, reverse=True):
        # A held pass would pull the whole truck's estimate early, so it is left out (spec §5.2.1).
        if r.car in fresh and r.arrived_at >= since and r not in held_rows:
            if len(car_arrivals.setdefault(r.car, [])) < settings.delay_max_records:
                car_arrivals[r.car].append(r)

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
        seen_at = held.get(s.id)
        if seen_at is not None:
            # Held pass: maybe passed; the estimate (if not yet past) is when the truck may come back.
            if at <= baseline.high:
                result[s.id] = _estimate(baseline, EtaStatus.maybe_passed, sched, data_time, seen_at)
            else:
                result[s.id] = EtaEstimate(status=EtaStatus.maybe_passed, seen_at=seen_at,
                                           scheduled_start=sched[0], scheduled_end=sched[1])
        elif at > baseline.high:
            # No pass seen: maybe passed until no pass can count any more (slot end + arrival_pass_after_min).
            gone = at > sched[1] + timedelta(minutes=settings.arrival_pass_after_min)
            result[s.id] = EtaEstimate(status=EtaStatus.passed if gone else EtaStatus.maybe_passed,
                                       scheduled_start=sched[0], scheduled_end=sched[1])
        else:
            result[s.id] = _estimate(baseline, status, sched, data_time)
    return result


def estimate(session: Session, stop_id: int, at: datetime) -> EtaEstimate | None:
    """One stop; None when the stop does not exist or is hidden (no coordinates / suspect)."""
    return estimate_many(session, [stop_id], at).get(stop_id)


DayRelation = Literal["past", "today", "future"]


def day_relation(day: date, now: datetime) -> DayRelation:
    """Where day sits relative to now's Taipei date."""
    today = now.astimezone(TAIPEI).date()
    return "past" if day < today else "today" if day == today else "future"


def day_arrivals(session: Session, stop_ids: list[int], day: date, now: datetime) -> dict[int, DayArrival]:
    """When the truck reached each stop on `day`, for the visible stops with a general slot that day
    (docs/specs/2026-12-17-chat-day-schedule-design.md §4.2). Past: the record, else an estimate.
    Today: only what happened by `now` (actual / seen / none), never an estimate. Future: an estimate.
    Only records with evidence_at <= now count; estimates use history before min(day, now's date).
    An early pass at a habit stop is `seen`, on any day, until the truck's GPS that day reaches slot end +
    arrival_pass_after_min: a worker that stopped right after the pass leaves no later record (as _held,
    with the truck's last ping instead of `now`)."""
    now = now.astimezone(TAIPEI)
    indexes = day_indexes(day)
    rows = session.execute(STOPS_SQL, {"ids": list(stop_ids), "day_indexes": indexes}).all()
    stops = {r.id: r for r in rows if r.start_time is not None}
    if not stops:
        return {}
    relation = day_relation(day, now)
    ids = sorted(stops)
    records = [] if relation == "future" else session.execute(
        TODAY_SQL, {"day": day, "at": now, "ids": ids, "cars": [], "day_indexes": indexes}).all()
    habit = habit_stops(session, sorted({r.stop_id for r in records}), day)
    early = [r for r in records if _early_habit_pass(r, habit, day)]
    midnight = datetime.combine(day, time(0), TAIPEI)
    last_ping = dict(session.execute(LAST_PING_SQL, {
        "cars": sorted({r.car for r in early}), "midnight": midnight,
        "at": min(now, midnight + timedelta(days=1))}).all()) if early else {}
    pass_after = timedelta(minutes=get_settings().arrival_pass_after_min)
    held = {r for r in early
            if last_ping.get(r.car) is None or last_ping[r.car] <= datetime.combine(day, r.end_time, TAIPEI) + pass_after}
    first_pass: dict[int, datetime] = {}
    first_held: dict[int, datetime] = {}
    for r in records:
        target = first_held if r in held else first_pass
        if r.stop_id not in target or r.arrived_at < target[r.stop_id]:
            target[r.stop_id] = r.arrived_at

    history: dict[int, Baseline] = {}
    if relation != "today":
        before = day if relation == "past" else now.date()
        history = historical_baselines(session, [i for i in ids if i not in first_pass and i not in first_held],
                                       day, before)

    result: dict[int, DayArrival] = {}
    for stop_id, s in stops.items():
        if stop_id in first_pass:
            result[stop_id] = DayArrival(source=ArrivalSource.actual, arrived_at=first_pass[stop_id])
        elif stop_id in first_held:
            result[stop_id] = DayArrival(source=ArrivalSource.seen, seen_at=first_held[stop_id])
        elif relation == "today":
            result[stop_id] = DayArrival(source=ArrivalSource.none)
        else:
            b = history.get(stop_id) or schedule_baseline(day, s.start_time, s.end_time)
            result[stop_id] = DayArrival(source=ArrivalSource.estimated, eta=b.eta, eta_low=b.low, eta_high=b.high,
                                         method=b.method)
    return result


LATEST_GPS_SQL = text("SELECT max(observed_at) FROM vehicle_observations WHERE observed_at <= :now")


def latest_gps_at(session: Session, now: datetime) -> datetime | None:
    """Newest GPS ping at or before `now`, from any truck: how far today's records can reach."""
    latest = session.execute(LATEST_GPS_SQL, {"now": now}).scalar()
    return None if latest is None else latest.astimezone(TAIPEI)
