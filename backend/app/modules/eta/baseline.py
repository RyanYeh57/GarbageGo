"""Usual arrival time of a stop: from the timetable, or from past detected arrivals."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.clock import TAIPEI
from app.core.config import get_settings

# Seconds after the service date's 00:00 Taipei; arrivals after midnight give > 86400, so the mean stays right.
HISTORY_SQL = text("""
SELECT stop_id, avg(sec) AS mean_s, min(sec) AS low_s, max(sec) AS high_s
FROM (SELECT stop_id,
             EXTRACT(EPOCH FROM arrived_at - (service_date::timestamp AT TIME ZONE 'Asia/Taipei')) AS sec
      FROM stop_arrivals
      WHERE stop_id = ANY(:ids) AND service_date >= :since AND service_date < :before
        AND EXTRACT(ISODOW FROM service_date) = :isodow) a
GROUP BY stop_id
HAVING count(*) >= :min_records
""")

# Unlike HISTORY_SQL, every weekday counts: the habit belongs to the stop, not to a weekday.
HABIT_SQL = text("""
SELECT stop_id
FROM stop_arrivals
WHERE stop_id = ANY(:ids) AND service_date >= :since AND service_date < :before
GROUP BY stop_id
HAVING count(*) >= :min_records
   AND avg(CASE WHEN early_pass_at IS NULL THEN 0 ELSE 1 END) >= :rate
""")


@dataclass(frozen=True)
class Baseline:
    eta: datetime
    low: datetime
    high: datetime
    method: str  # "schedule" or "historical_avg"


def _at(day: date, t: time) -> datetime:
    return datetime.combine(day, t, TAIPEI)


def schedule_baseline(day: date, start: time, end: time) -> Baseline:
    """Slot midpoint, widened by the development-period P10/P90 offsets (slots are often a single instant)."""
    s = get_settings()
    start_at, end_at = _at(day, start), _at(day, end)
    return Baseline(
        eta=start_at + (end_at - start_at) / 2,
        low=start_at + timedelta(minutes=s.schedule_offset_low_min),
        high=end_at + timedelta(minutes=s.schedule_offset_high_min),
        method="schedule",
    )


def historical_baselines(session: Session, stop_ids: list[int], day: date, before: date) -> dict[int, Baseline]:
    """Mean / earliest / latest time of day of past arrivals on day's weekday, service dates in
    [before - history_weeks, before). Stops with fewer than history_min_records are left out."""
    s = get_settings()
    if not stop_ids:
        return {}
    rows = session.execute(HISTORY_SQL, {
        "ids": stop_ids, "before": before, "since": before - timedelta(weeks=s.history_weeks),
        "isodow": day.isoweekday(), "min_records": s.history_min_records,
    }).all()
    midnight = _at(day, time(0))

    def clock(seconds) -> datetime:
        return midnight + timedelta(seconds=round(float(seconds)))

    return {r.stop_id: Baseline(clock(r.mean_s), clock(r.low_s), clock(r.high_s), "historical_avg") for r in rows}


def habit_stops(session: Session, stop_ids: list[int], before: date) -> set[int]:
    """Stops where the truck often passes early and comes back: at least habit_min_records arrivals with
    service dates in [before - history_weeks, before), and at least habit_rate_min of them with an early pass."""
    s = get_settings()
    if not stop_ids:
        return set()
    rows = session.execute(HABIT_SQL, {
        "ids": stop_ids, "before": before, "since": before - timedelta(weeks=s.history_weeks),
        "min_records": s.habit_min_records, "rate": s.habit_rate_min,
    }).all()
    return {r.stop_id for r in rows}
