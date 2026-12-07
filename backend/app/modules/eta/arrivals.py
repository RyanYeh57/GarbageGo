"""Arrival detection: when did the truck pass each stop? Writes stop_arrivals.

For each visible stop with a general slot that day, link the truck's consecutive GPS pings
(at most max_ping_gap_min apart) into segments, find the segment closest to the stop
(EPSG:3826, metres) and, if it is within the radius, interpolate the passing time.
evidence_at is the later ping's time: an estimate at `at` may only use arrivals with
evidence_at <= at (docs/specs/2026-12-07-eta-design.md §4.1, §4.5).

CLI (HOST_DATABASE_URL, commits unless --dry-run):
    python -m app.modules.eta.arrivals --from 2026-10-05 --to 2026-11-19 [--radius-m 100] [--dry-run]
"""
import argparse
import sys
import time as clock
from datetime import date, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings

METHOD = "interpolated"

# One row per stop: the closest segment within the radius. Every ping is also a zero-length segment,
# so a lone ping near the stop still counts. Ties go to the earliest arrival, then earliest evidence.
_DETECT = """
WITH cand AS (
    SELECT s.id AS stop_id, s.car_licence AS car, ST_Transform(s.geom, 3826) AS g,
           (CAST(:day AS date) + sc.start_time) AT TIME ZONE 'Asia/Taipei' - make_interval(mins => :before) AS w0,
           (CAST(:day AS date) + sc.end_time) AT TIME ZONE 'Asia/Taipei' + make_interval(mins => :after) AS w1
    FROM collection_stops s JOIN collection_schedules sc ON sc.stop_id = s.id
    WHERE s.geom IS NOT NULL AND s.geocode_level <> 'suspect' AND s.car_licence IS NOT NULL
      AND sc.kind = 'general' AND sc.day_index = ANY(:day_indexes)
), pings AS (
    SELECT c.stop_id, c.car, c.g, v.observed_at AS t1, ST_Transform(v.geom, 3826) AS p1,
           LEAD(v.observed_at) OVER w AS t2, LEAD(ST_Transform(v.geom, 3826)) OVER w AS p2
    FROM cand c JOIN vehicle_observations v ON v.car = c.car AND v.observed_at BETWEEN c.w0 AND c.w1
    WINDOW w AS (PARTITION BY c.stop_id ORDER BY v.observed_at)
), segs AS (
    SELECT stop_id, car, g, t1, t1 AS t2, p1 AS seg FROM pings
    UNION ALL
    SELECT stop_id, car, g, t1, t2, ST_MakeLine(p1, p2) FROM pings
    WHERE t2 IS NOT NULL AND t2 - t1 <= make_interval(mins => :gap)
), scored AS (
    SELECT stop_id, car, t2 AS evidence_at, ST_Distance(g, seg) AS d,
           t1 + (CASE WHEN t2 = t1 OR ST_Length(seg) = 0 THEN 0 ELSE ST_LineLocatePoint(seg, g) END)
                * (t2 - t1) AS arrived_at
    FROM segs
)
SELECT DISTINCT ON (stop_id) stop_id, car, arrived_at, evidence_at
FROM scored WHERE d <= :radius
ORDER BY stop_id, d, arrived_at, evidence_at
"""
COUNT_SQL = text(f"SELECT count(*) FROM ({_DETECT}) a")
DELETE_SQL = text("DELETE FROM stop_arrivals WHERE service_date = :day")
INSERT_SQL = text(f"""INSERT INTO stop_arrivals (stop_id, car, service_date, arrived_at, method, evidence_at)
    SELECT stop_id, car, :day, arrived_at, '{METHOD}', evidence_at FROM ({_DETECT}) a""")


def day_indexes(day: date) -> list[int]:
    """84004 day_index values that fall on day's weekday; none on national holidays."""
    settings = get_settings()
    if day in settings.national_holidays:
        return []
    return [d for d, w in settings.schedule_day_index_to_iso_weekday.items() if w == day.isoweekday()]


def detect_arrivals(session: Session, start: date, end: date, radius_m: float | None = None,
                    write: bool = True) -> int:
    """Detect arrivals for every service date start..end (inclusive). Returns how many were found.
    write=True replaces that day's stop_arrivals rows; write=False only counts. Does not commit."""
    settings = get_settings()
    total = 0
    day = start
    while day <= end:
        indexes = day_indexes(day)
        if indexes:
            params = {"day": day, "day_indexes": indexes, "gap": settings.max_ping_gap_min,
                      "before": settings.arrival_window_before_min, "after": settings.arrival_window_after_min,
                      "radius": settings.arrival_radius_m if radius_m is None else radius_m}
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
