"""Recommendation catch-rate evaluation (docs/specs/2026-12-15-recommendation-catch-rate-design.md).

Replays past days: a simulated user near a stop asks shortly before its slot, each method recommends using
only what was known at that time, and the detected arrival (stop_arrivals) says whether the walk made it.
"""
import math
import random
from datetime import date, datetime, timedelta
from typing import Literal, NamedTuple

from app.api.schemas import StopCandidate, WasteKind
from app.core.clock import TAIPEI
from app.modules.gis.service import EARTH_RADIUS_M

Outcome = Literal["caught", "missed", "unknown"]

OFFSET_M = (100, 400)  # simulated user distance from the anchor stop
LEAD_MIN = (0, 60)  # question time = anchor slot start minus this many minutes


class Anchor(NamedTuple):
    stop_id: int
    lat: float
    lon: float
    service_date: date
    start: datetime  # slot start, Taipei


class Question(NamedTuple):
    service_date: date
    lat: float
    lon: float
    at: datetime


def offset_point(lat: float, lon: float, distance_m: float, bearing_deg: float) -> tuple[float, float]:
    """Point distance_m away from (lat, lon) along bearing_deg (spherical destination formula)."""
    d = distance_m / EARTH_RADIUS_M
    b, p1, l1 = math.radians(bearing_deg), math.radians(lat), math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), math.degrees(l2)


def make_questions(anchors: list[Anchor], n: int, seed: int) -> list[Question]:
    rng = random.Random(seed)
    questions = []
    for _ in range(n):
        a = rng.choice(anchors)
        lat, lon = offset_point(a.lat, a.lon, rng.uniform(*OFFSET_M), rng.uniform(0, 360))
        at = (a.start - timedelta(minutes=rng.randint(*LEAD_MIN))).replace(second=0, microsecond=0)
        questions.append(Question(a.service_date, lat, lon, at))
    return questions


def judge(arrivals: list[datetime], user_at: datetime) -> tuple[Outcome, float | None]:
    """caught (with minutes waited for the first arrival at or after user_at), missed, or unknown (no record)."""
    if not arrivals:
        return "unknown", None
    later = [a for a in arrivals if a >= user_at]
    if not later:
        return "missed", None
    return "caught", (min(later) - user_at).total_seconds() / 60


def nearest_pick(stops: list[StopCandidate], at: datetime) -> StopCandidate | None:
    """The `nearest` baseline: first stop (stops come nearest first) with a general slot not yet ended at `at`."""
    day = at.astimezone(TAIPEI).date()
    for s in stops:
        if any(slot.kind is WasteKind.general and at <= datetime.combine(day, slot.end, TAIPEI)
               for slot in s.today_slots):
            return s
    return None
