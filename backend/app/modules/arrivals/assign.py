"""Which truck serves a stop: 84004 plate first, route truck when the plate truck is not seen (pure).

Spec: docs/specs/2026-12-06-stop-arrivals.md §4. A route = all stops with the same 84004 plate on the same
weekday; the route truck is the truck seen at the most (stop, day) pairs of that route in the history window.
"""
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Assignment:
    car: str
    car_source: str  # plate / route
    evidence_days: int


def route_trucks(stop_days: Mapping[tuple[str, int, str], int]) -> dict[tuple[str, int], str]:
    """(plate, weekday, car) -> stop-days seen  =>  (plate, weekday) -> truck with the most stop-days.
    Ties go to the smaller car id so the result does not depend on input order."""
    best: dict[tuple[str, int], tuple[int, str]] = {}
    for (plate, weekday, car), n in stop_days.items():
        key = (plate, weekday)
        cur = best.get(key)
        if cur is None or n > cur[0] or (n == cur[0] and car < cur[1]):
            best[key] = (n, car)
    return {k: car for k, (_, car) in best.items()}


def choose_car(plate: str, route_car: str | None, plate_days: int, route_days: int,
               window_days: int, share_min: float) -> Assignment:
    """Switch to the route truck only when the plate truck is seen on < share_min of the window days AND the
    route truck is seen more often; otherwise keep the plate (never give up on a stop)."""
    if (window_days > 0 and route_car is not None and route_car != plate
            and plate_days / window_days < share_min and route_days > plate_days):
        return Assignment(route_car, "route", route_days)
    return Assignment(plate, "plate", plate_days)
