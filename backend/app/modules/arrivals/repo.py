"""Database reads and writes for arrival detection. No commits here; the caller owns the transaction."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.clock import TAIPEI
from app.modules.arrivals.detect import Fix, to_xy

STOP_FILTER = "s.geom IS NOT NULL AND s.car_licence IS NOT NULL AND coalesce(s.geocode_level, '') <> 'suspect'"


@dataclass(frozen=True)
class Slot:
    stop_id: int
    plate: str
    lon: float
    lat: float
    start: time
    end: time


def day_start(d: date) -> datetime:
    return datetime.combine(d, time(0), tzinfo=TAIPEI)


def slots_for_date(session: Session, day_index: int) -> list[Slot]:
    """General-waste slots of every usable stop for one 84004 day_index."""
    rows = session.execute(text(f"""
        SELECT s.id, s.car_licence, ST_X(s.geom) AS lon, ST_Y(s.geom) AS lat, c.start_time, c.end_time
        FROM collection_schedules c JOIN collection_stops s ON s.id = c.stop_id
        WHERE c.kind = 'general' AND c.day_index = :di AND {STOP_FILTER}
        ORDER BY s.id"""), {"di": day_index}).all()
    return [Slot(r.id, r.car_licence, r.lon, r.lat, r.start_time, r.end_time) for r in rows]


def fixes_for_day(session: Session, d: date, cars: set[str]) -> dict[str, list[Fix]]:
    """GPS of the given cars from d 00:00 to d+1 03:00 (Taipei), projected, ordered by time."""
    if not cars:
        return {}
    rows = session.execute(text("""
        SELECT car, observed_at, collected_at, ST_X(geom) AS lon, ST_Y(geom) AS lat
        FROM vehicle_observations
        WHERE observed_at >= :t0 AND observed_at < :t1 AND car = ANY(:cars)
        ORDER BY car, observed_at"""),
        {"t0": day_start(d), "t1": day_start(d) + timedelta(hours=27), "cars": sorted(cars)}).all()
    out: dict[str, list[Fix]] = defaultdict(list)
    for r in rows:
        x, y = to_xy(r.lon, r.lat)
        out[r.car].append(Fix(t=r.observed_at.timestamp(), x=x, y=y, known_at=r.collected_at.timestamp()))
    return out


def gps_dates(session: Session, start: date, end: date) -> set[date]:
    """Dates in [start, end) that have any GPS at all (days the collector was down are not evidence)."""
    rows = session.execute(text("""
        SELECT DISTINCT (observed_at AT TIME ZONE 'Asia/Taipei')::date AS d FROM vehicle_observations
        WHERE observed_at >= :t0 AND observed_at < :t1"""), {"t0": day_start(start), "t1": day_start(end)}).all()
    return {r.d for r in rows}


def stop_days_seen(session: Session, start: date, end: date, excluded: set[date], day_index_of_isodow: dict[int, int],
                   radius_m: float, window_min: int, max_gap_min: int) -> list:
    """For dates in [start, end) minus excluded: (stop_id, plate, isodow, car, days) = on how many days the car's
    track (fixes + segments <= max_gap_min) came within radius_m of the stop while overlapping its slot window."""
    values = ", ".join(f"({iso}, {di})" for iso, di in day_index_of_isodow.items())
    return session.execute(text(f"""
        WITH obs AS (
            SELECT car, observed_at AS t1, geom,
                   LEAD(observed_at) OVER w AS t2, LEAD(geom) OVER w AS g2
            FROM vehicle_observations
            WHERE observed_at >= :t0 AND observed_at < :t1
            WINDOW w AS (PARTITION BY car ORDER BY observed_at)
        ), seg AS (
            SELECT car, t1,
                   CASE WHEN t2 - t1 <= make_interval(mins => :gap) THEN t2 ELSE t1 END AS t2,
                   CASE WHEN t2 - t1 <= make_interval(mins => :gap) THEN ST_MakeLine(geom, g2) ELSE geom END AS g,
                   (t1 AT TIME ZONE 'Asia/Taipei')::date AS d
            FROM obs
        ), dmap(isodow, day_index) AS (VALUES {values})
        SELECT s.id AS stop_id, s.car_licence AS plate, dmap.isodow, seg.car, count(DISTINCT seg.d) AS days
        FROM seg
        JOIN dmap ON dmap.isodow = extract(isodow FROM seg.d)
        JOIN collection_schedules c ON c.day_index = dmap.day_index AND c.kind = 'general'
        JOIN collection_stops s ON s.id = c.stop_id AND {STOP_FILTER}
        WHERE NOT (seg.d = ANY(:excluded))
          AND ST_DWithin(seg.g, s.geom, :deg)
          AND ST_DWithin(seg.g::geography, s.geom::geography, :r)
          AND seg.t2 >= ((seg.d + c.start_time) AT TIME ZONE 'Asia/Taipei') - make_interval(mins => :win)
          AND seg.t1 <= ((seg.d + c.end_time) AT TIME ZONE 'Asia/Taipei') + make_interval(mins => :win)
        GROUP BY s.id, s.car_licence, dmap.isodow, seg.car"""),
        {"t0": day_start(start), "t1": day_start(end), "gap": max_gap_min, "win": window_min, "r": radius_m,
         "deg": radius_m / 100_000 * 1.5,  # index prefilter in degrees, generous at Taichung latitude
         "excluded": sorted(excluded)}).all()


def assignments_for(session: Session, isodow: int, d: date) -> dict[int, tuple[str, str]]:
    """stop_id -> (car, car_source) from the latest assignment with valid_from <= d."""
    rows = session.execute(text("""
        SELECT DISTINCT ON (stop_id) stop_id, car, car_source FROM stop_car_assignments
        WHERE weekday = :wd AND valid_from <= :d ORDER BY stop_id, valid_from DESC"""), {"wd": isodow, "d": d}).all()
    return {r.stop_id: (r.car, r.car_source) for r in rows}


def replace_assignments(session: Session, valid_from: date, rows: list[dict]) -> None:
    session.execute(text("DELETE FROM stop_car_assignments WHERE valid_from = :v"), {"v": valid_from})
    if rows:
        session.execute(text("""
            INSERT INTO stop_car_assignments (stop_id, weekday, valid_from, car, car_source, plate_car,
                                              evidence_days, window_days, computed_at)
            VALUES (:stop_id, :weekday, :valid_from, :car, :car_source, :plate_car,
                    :evidence_days, :window_days, now())"""), rows)


def replace_arrivals(session: Session, d: date, rows: list[dict]) -> None:
    session.execute(text("DELETE FROM stop_arrivals WHERE service_date = :d"), {"d": d})
    if rows:
        session.execute(text("""
            INSERT INTO stop_arrivals (stop_id, car, service_date, arrived_at, method, evidence_at,
                                       min_dist_m, n_passes, car_source)
            VALUES (:stop_id, :car, :service_date, :arrived_at, :method, :evidence_at,
                    :min_dist_m, :n_passes, :car_source)"""), rows)
