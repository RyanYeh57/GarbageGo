"""GIS module: nearby stops, stop details and walking routes. Other modules call this file only."""
import math
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.schemas import (
    GeocodeLevel, ScheduleSlot, StopCandidate, StopDetail, WalkEstimate, WalkRoute, WasteKind, WeeklySlot,
)
from app.core.config import get_settings
from app.modules.gis import valhalla

# DB geocode_level -> API value (architect decision 2026-12-07, api-reference.md §4 gaps 1-3):
# stops without coordinates or with `suspect` ones are hidden; TGOS coordinates are reported as approximate.
VISIBLE = "s.geom IS NOT NULL AND s.geocode_level <> 'suspect'"
LEVEL_ALIASES = {"tgos": GeocodeLevel.approx_nearby_number}
# A 2 km radius in the city finds ~1,800 stops; the app only needs the nearest (architect decision 2026-12-07).
MAX_NEARBY = 50

STOP_COLUMNS = "s.id, s.area, s.village, s.caption, s.geocode_level, ST_Y(s.geom) AS lat, ST_X(s.geom) AS lon"

NEARBY_SQL = text(f"""
    SELECT {STOP_COLUMNS}, round(ST_Distance(s.geom::geography, p.g))::int AS distance_m
    FROM collection_stops s,
         (SELECT ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography AS g) p
    WHERE {VISIBLE} AND ST_DWithin(s.geom::geography, p.g, :radius)
    ORDER BY distance_m, s.id
    LIMIT :limit
""")

DETAIL_SQL = text(f"SELECT {STOP_COLUMNS}, s.car_licence FROM collection_stops s WHERE s.id = :id AND {VISIBLE}")

SLOTS_SQL = text("""
    SELECT stop_id, day_index, kind, start_time, end_time FROM collection_schedules
    WHERE stop_id = ANY(:ids) AND day_index = ANY(:day_indexes)
    ORDER BY stop_id, start_time, kind
""")


def _day_indexes(at: datetime) -> list[int]:
    """84004 day_index values that fall on at's weekday; none on national holidays."""
    settings = get_settings()
    if at.date() in settings.national_holidays:
        return []
    weekday = at.isoweekday()
    return [d for d, w in settings.schedule_day_index_to_iso_weekday.items() if w == weekday]


def _base_fields(r) -> dict:
    return dict(id=r.id, area=r.area, village=r.village, address=r.caption, lat=r.lat, lon=r.lon,
                geocode_level=LEVEL_ALIASES.get(r.geocode_level) or GeocodeLevel(r.geocode_level))


def find_nearby_stops(session: Session, lat: float, lon: float, radius_m: int, at: datetime,
                      limit: int | None = MAX_NEARBY) -> list[StopCandidate]:
    """Up to `limit` stops (None: all) within radius_m metres (straight line) of (lat, lon), nearest first,
    with at's slots."""
    rows = session.execute(NEARBY_SQL, {"lat": lat, "lon": lon, "radius": radius_m, "limit": limit}).all()
    slots: dict[int, list[ScheduleSlot]] = {r.id: [] for r in rows}
    day_indexes = _day_indexes(at)
    if rows and day_indexes:
        for s in session.execute(SLOTS_SQL, {"ids": list(slots), "day_indexes": day_indexes}):
            slots[s.stop_id].append(ScheduleSlot(kind=WasteKind(s.kind), start=s.start_time, end=s.end_time))
    return [StopCandidate(**_base_fields(r), today_slots=slots[r.id], distance_m=r.distance_m) for r in rows]


def get_stop_detail(session: Session, stop_id: int) -> StopDetail | None:
    """One stop with its weekly slots, or None when it does not exist or is hidden."""
    r = session.execute(DETAIL_SQL, {"id": stop_id}).one_or_none()
    if r is None:
        return None
    to_weekday = get_settings().schedule_day_index_to_iso_weekday
    rows = session.execute(SLOTS_SQL, {"ids": [stop_id], "day_indexes": list(to_weekday)})
    weekly = [WeeklySlot(weekday=to_weekday[s.day_index], kind=WasteKind(s.kind), start=s.start_time, end=s.end_time)
              for s in rows]
    weekly.sort(key=lambda w: (w.weekday, w.start, w.kind.value))
    # 6 stops have no plate in 84004; "" instead of null keeps the contract (architect decision 2026-12-07).
    return StopDetail(**_base_fields(r), car_licence=r.car_licence or "", weekly=weekly)


# Straight-line fallback when Valhalla fails (backend-architecture.md §7).
DETOUR_FACTOR = 1.3
WALK_SPEED_MPS = 1.2
EARTH_RADIUS_M = 6_371_008.8


def _straight_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle (haversine) distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def _fallback_walk(from_lat: float, from_lon: float, to_lat: float, to_lon: float) -> tuple[int, int]:
    """Straight line x detour factor at walking speed -> (duration_s, distance_m)."""
    walk_m = _straight_m(from_lat, from_lon, to_lat, to_lon) * DETOUR_FACTOR
    return round(walk_m / WALK_SPEED_MPS), round(walk_m)


def walk_route(from_lat: float, from_lon: float, to_lat: float, to_lon: float) -> WalkRoute:
    """Walking route from Valhalla; a straight line marked `fallback` when Valhalla fails."""
    try:
        duration_s, distance_m, coords = valhalla.route((from_lat, from_lon), (to_lat, to_lon))
        return WalkRoute(duration_s=duration_s, distance_m=distance_m, method="valhalla", coordinates=coords)
    except valhalla.ValhallaError:
        duration_s, distance_m = _fallback_walk(from_lat, from_lon, to_lat, to_lon)
        return WalkRoute(duration_s=duration_s, distance_m=distance_m, method="fallback",
                         coordinates=[(from_lon, from_lat), (to_lon, to_lat)])


def _straight_estimate(origin: tuple[float, float], target: tuple[float, float]) -> WalkEstimate:
    duration_s, distance_m = _fallback_walk(*origin, *target)
    return WalkEstimate(duration_s=duration_s, distance_m=distance_m, method="fallback")


def straight_walk(origin: tuple[float, float], targets: dict[int, tuple[float, float]]) -> dict[int, WalkEstimate]:
    """Straight-line walking estimate (marked `fallback`) to many stops, without calling Valhalla."""
    return {stop_id: _straight_estimate(origin, target) for stop_id, target in targets.items()}


def walk_times(origin: tuple[float, float], targets: dict[int, tuple[float, float]]) -> dict[int, WalkEstimate]:
    """Walking time to many stops (id -> (lat, lon)) in one Valhalla call. A failed call, or a stop
    Valhalla cannot reach, falls back to the straight-line estimate marked `fallback`."""
    if not targets:
        return {}
    ids = list(targets)
    try:
        rows = valhalla.matrix(origin, [targets[i] for i in ids])
    except valhalla.ValhallaError:
        rows = [None] * len(ids)
    walks = {}
    for stop_id, row in zip(ids, rows):
        if row is None:
            walks[stop_id] = _straight_estimate(origin, targets[stop_id])
        else:
            walks[stop_id] = WalkEstimate(duration_s=row[0], distance_m=row[1], method="valhalla")
    return walks
