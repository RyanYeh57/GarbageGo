"""GIS module: nearby stops (walk times come later). Other modules call this file only."""
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.schemas import GeocodeLevel, ScheduleSlot, StopCandidate, WasteKind
from app.core.config import get_settings

# DB geocode_level -> API value (architect decision 2026-12-07, api-reference.md §4 gaps 1-2):
# `suspect` stops are hidden; TGOS coordinates are reported as approximate.
HIDDEN_LEVELS = ("suspect",)
LEVEL_ALIASES = {"tgos": GeocodeLevel.approx_nearby_number}
# A 2 km radius in the city finds ~1,800 stops; the app only needs the nearest (architect decision 2026-12-07).
MAX_NEARBY = 50

NEARBY_SQL = text("""
    SELECT s.id, s.area, s.village, s.caption, s.geocode_level,
           ST_Y(s.geom) AS lat, ST_X(s.geom) AS lon,
           round(ST_Distance(s.geom::geography, p.g))::int AS distance_m
    FROM collection_stops s,
         (SELECT ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography AS g) p
    WHERE s.geom IS NOT NULL
      AND s.geocode_level <> ALL(:hidden)
      AND ST_DWithin(s.geom::geography, p.g, :radius)
    ORDER BY distance_m, s.id
    LIMIT :limit
""")

SLOTS_SQL = text("""
    SELECT stop_id, kind, start_time, end_time FROM collection_schedules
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


def find_nearby_stops(session: Session, lat: float, lon: float, radius_m: int, at: datetime) -> list[StopCandidate]:
    """Up to MAX_NEARBY stops within radius_m metres (straight line) of (lat, lon), nearest first, with at's slots."""
    rows = session.execute(NEARBY_SQL, {"lat": lat, "lon": lon, "radius": radius_m,
                                        "hidden": list(HIDDEN_LEVELS), "limit": MAX_NEARBY}).all()
    slots: dict[int, list[ScheduleSlot]] = {r.id: [] for r in rows}
    day_indexes = _day_indexes(at)
    if rows and day_indexes:
        for s in session.execute(SLOTS_SQL, {"ids": list(slots), "day_indexes": day_indexes}):
            slots[s.stop_id].append(ScheduleSlot(kind=WasteKind(s.kind), start=s.start_time, end=s.end_time))
    return [
        StopCandidate(
            id=r.id, area=r.area, village=r.village, address=r.caption, lat=r.lat, lon=r.lon,
            geocode_level=LEVEL_ALIASES.get(r.geocode_level) or GeocodeLevel(r.geocode_level),
            today_slots=slots[r.id], distance_m=r.distance_m,
        )
        for r in rows
    ]
