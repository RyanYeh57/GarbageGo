"""Arrival detection: when did the truck pass each stop? Writes stop_arrivals.

For each visible stop with a general slot that day, link the truck's consecutive GPS pings
(at most max_ping_gap_min apart) into segments and interpolate when each segment passes the stop
(EPSG:3826, metres). A pass counts only within the radius and between slot start -
arrival_pass_before_min and slot end + arrival_pass_after_min; the arrival is the counted pass
closest in time to the slot (docs/specs/2026-12-08-eta-passed-window-design.md §4).
evidence_at is the later ping's time: an estimate at `at` may only use arrivals with
evidence_at <= at (docs/specs/2026-12-07-eta-design.md §4.1, §4.5).
The backfill also records early_pass_at: the pass a live worker would have picked habit_gap_min before
the arrival (counted passes with evidence_at <= arrived_at - habit_gap_min), or NULL if there was none
(docs/specs/2026-12-08-eta-maybe-passed-design.md §5.1).

CLI (HOST_DATABASE_URL, commits unless --dry-run):
    python -m app.modules.eta.arrivals --from 2026-10-05 --to 2026-11-19 [--radius-m 100] [--dry-run]
"""
import argparse
import sys
import time as clock
from datetime import date, datetime, time, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.clock import TAIPEI
from app.core.config import get_settings

METHOD = "interpolated"

# `ok` holds the counted passes: within the radius, time in [s0 - pass_before, s1 + pass_after].
# GPS is read from the wider w0..w1 so a segment can start before the pass window. Every ping is also
# a zero-length segment, so a lone ping near the stop still counts.
# {scope} and {cutoff} are empty for the backfill; detect_as_of fills them in.
_OK = """
WITH cand AS (
    SELECT s.id AS stop_id, s.car_licence AS car, ST_Transform(s.geom, 3826) AS g, sc.start_time, sc.end_time,
           (CAST(:day AS date) + sc.start_time) AT TIME ZONE 'Asia/Taipei' AS s0,
           (CAST(:day AS date) + sc.end_time) AT TIME ZONE 'Asia/Taipei' AS s1
    FROM collection_stops s JOIN collection_schedules sc ON sc.stop_id = s.id
    WHERE s.geom IS NOT NULL AND s.geocode_level <> 'suspect' AND s.car_licence IS NOT NULL
      AND sc.kind = 'general' AND sc.day_index = ANY(:day_indexes){scope}
), win AS (
    SELECT *, s0 - make_interval(mins => :before) AS w0, s1 + make_interval(mins => :after) AS w1 FROM cand
), pings AS (
    SELECT c.stop_id, c.car, c.g, c.start_time, c.end_time, c.s0, c.s1,
           v.observed_at AS t1, ST_Transform(v.geom, 3826) AS p1,
           LEAD(v.observed_at) OVER w AS t2, LEAD(ST_Transform(v.geom, 3826)) OVER w AS p2
    FROM win c JOIN vehicle_observations v ON v.car = c.car AND v.observed_at BETWEEN c.w0 AND c.w1{cutoff}
    WINDOW w AS (PARTITION BY c.stop_id ORDER BY v.observed_at)
), segs AS (
    SELECT stop_id, car, g, start_time, end_time, s0, s1, t1, t1 AS t2, p1 AS seg FROM pings
    UNION ALL
    SELECT stop_id, car, g, start_time, end_time, s0, s1, t1, t2, ST_MakeLine(p1, p2) FROM pings
    WHERE t2 IS NOT NULL AND t2 - t1 <= make_interval(mins => :gap)
), scored AS (
    SELECT stop_id, car, start_time, end_time, s0, s1, t2 AS evidence_at, ST_Distance(g, seg) AS d,
           t1 + (CASE WHEN t2 = t1 OR ST_Length(seg) = 0 THEN 0 ELSE ST_LineLocatePoint(seg, g) END)
                * (t2 - t1) AS arrived_at
    FROM segs
), ok AS (
    SELECT * FROM scored
    WHERE d <= :radius
      AND arrived_at BETWEEN s0 - make_interval(mins => :pass_before) AND s1 + make_interval(mins => :pass_after)
)"""
# Which counted pass is the arrival: the one closest in time to the slot (0 inside s0..s1), then the
# closest in space, then the earliest. The early pass below uses the same order.
_ORDER = "GREATEST(s0 - arrived_at, arrived_at - s1, interval '0'), d, arrived_at, evidence_at"
_PICK = f"""
SELECT DISTINCT ON (stop_id) stop_id, car, arrived_at, evidence_at, start_time, end_time
FROM ok
ORDER BY stop_id, {_ORDER}
"""
_DETECT = _OK + _PICK  # one row per stop
_FULL_OK = _OK.format(scope="", cutoff="")
_FULL_DAY = _DETECT.format(scope="", cutoff="")
COUNT_SQL = text(f"SELECT count(*) FROM ({_FULL_DAY}) a")
DELETE_SQL = text("DELETE FROM stop_arrivals WHERE service_date = :day")
# The full-day arrival plus early_pass_at: among counted passes with evidence_at <= arrival - gap_early,
# the one the same order picks, i.e. what detect_as_of(day, arrival - gap_early) would return. A join and
# DISTINCT ON instead of a correlated subquery, so `ok` is scanned once.
_BACKFILL = f"""{_FULL_OK}, pick AS ({_PICK}), early AS (
    SELECT DISTINCT ON (stop_id) stop_id, arrived_at AS early_pass_at
    FROM ok JOIN (SELECT stop_id, arrived_at AS final_at FROM pick) f USING (stop_id)
    WHERE evidence_at <= final_at - make_interval(mins => :gap_early)
    ORDER BY stop_id, {_ORDER}
)
SELECT stop_id, car, arrived_at, evidence_at, early_pass_at FROM pick LEFT JOIN early USING (stop_id)
"""
INSERT_SQL = text(f"""INSERT INTO stop_arrivals (stop_id, car, service_date, arrived_at, method, evidence_at,
                                  early_pass_at)
    SELECT stop_id, car, :day, arrived_at, '{METHOD}', evidence_at, early_pass_at FROM ({_BACKFILL}) a""")


def day_indexes(day: date) -> list[int]:
    """84004 day_index values that fall on day's weekday; none on national holidays."""
    settings = get_settings()
    if day in settings.national_holidays:
        return []
    return [d for d, w in settings.schedule_day_index_to_iso_weekday.items() if w == day.isoweekday()]


AS_OF_SQL = text(_DETECT.format(
    scope=" AND (s.id = ANY(:stop_ids) OR s.car_licence = ANY(:cars))",
    # The lower bound (service-date midnight minus the window) is implied by w0, but stating it lets
    # the planner read one day of GPS instead of everything before :as_of (0.7 s -> 0.06 s per call).
    cutoff=" AND v.observed_at >= :lo AND v.observed_at <= :as_of"))


def _params(day: date, indexes: list[int], radius_m: float | None) -> dict:
    settings = get_settings()
    return {"day": day, "day_indexes": indexes, "gap": settings.max_ping_gap_min,
            "before": settings.arrival_window_before_min, "after": settings.arrival_window_after_min,
            "pass_before": settings.arrival_pass_before_min, "pass_after": settings.arrival_pass_after_min,
            "radius": settings.arrival_radius_m if radius_m is None else radius_m,
            "gap_early": settings.habit_gap_min}


def detect_as_of(session: Session, day: date, at: datetime, stop_ids: list[int], cars: list[str],
                 radius_m: float | None = None) -> list:
    """Arrivals on service date `day` that a live worker could have recorded by `at`: only GPS observed
    at or before `at` is used. Covers stop_ids plus every stop of the given cars. Rows carry
    stop_id, car, arrived_at, evidence_at, start_time, end_time. Writes nothing (evaluation)."""
    indexes = day_indexes(day)
    if not indexes or not (stop_ids or cars):
        return []
    params = _params(day, indexes, radius_m)
    lo = datetime.combine(day, time(0), TAIPEI) - timedelta(minutes=params["before"])
    params |= {"stop_ids": list(stop_ids), "cars": list(cars), "as_of": at, "lo": lo}
    return session.execute(AS_OF_SQL, params).all()


def detect_arrivals(session: Session, start: date, end: date, radius_m: float | None = None,
                    write: bool = True) -> int:
    """Detect arrivals for every service date start..end (inclusive). Returns how many were found.
    write=True replaces that day's stop_arrivals rows; write=False only counts. Does not commit."""
    total = 0
    day = start
    while day <= end:
        indexes = day_indexes(day)
        if indexes:
            params = _params(day, indexes, radius_m)
            if write:
                session.execute(DELETE_SQL, {"day": day})
                total += session.execute(INSERT_SQL, params).rowcount
            else:
                total += session.execute(COUNT_SQL, params).scalar_one()
        day += timedelta(days=1)
    return total


def run_cli(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m app.modules.eta.arrivals")
    p.add_argument("--from", dest="start", required=True, type=date.fromisoformat)
    p.add_argument("--to", dest="end", required=True, type=date.fromisoformat)
    p.add_argument("--radius-m", type=float)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)

    from app.db.session import get_engine

    url = get_settings().host_database_url
    if not url:
        print("HOST_DATABASE_URL is not set")
        return 1
    started = clock.monotonic()
    with Session(get_engine(url)) as session:
        found = detect_arrivals(session, a.start, a.end, a.radius_m, write=not a.dry_run)
        if not a.dry_run:
            session.commit()
    verb = "found (dry run)" if a.dry_run else "written"
    print(f"{found} arrivals {verb}, {a.start}..{a.end}, {clock.monotonic() - started:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))
