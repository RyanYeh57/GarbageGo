"""Valhalla pedestrian routing over HTTP (FOSSGIS public server by default). Used by gis/service.py only."""
import logging

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)

TIMEOUT_S = 5  # slower than this -> straight-line fallback (backend-architecture.md §7)
SHAPE_PRECISION = 1e6  # Valhalla encodes shapes at precision 6, not Google's 5

Point = tuple[float, float]  # (lat, lon)


class ValhallaError(Exception):
    pass


def decode_shape(shape: str) -> list[tuple[float, float]]:
    """Encoded polyline (precision 6) -> [(lon, lat), ...] in GeoJSON order."""
    coords, index, lat, lon = [], 0, 0, 0
    while index < len(shape):
        deltas = []
        for _ in range(2):
            result, shift = 0, 0
            while True:
                b = ord(shape[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        coords.append((lon / SHAPE_PRECISION, lat / SHAPE_PRECISION))
    return coords


def _location(p: Point) -> dict:
    return {"lat": p[0], "lon": p[1]}


def _post(action: str, body: dict, client: httpx.Client | None) -> dict:
    """POST a pedestrian request and return the JSON body. Any failure -> ValhallaError."""
    try:
        with client or httpx.Client(timeout=TIMEOUT_S) as http:
            response = http.post(f"{get_settings().valhalla_url}/{action}",
                                 json={**body, "costing": "pedestrian", "units": "kilometers"})
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        # Log the error type only: the coordinates are the user's location (AGENTS.md §9.4).
        log.warning("valhalla %s failed: %s", action, type(exc).__name__)
        raise ValhallaError(type(exc).__name__) from exc


def route(start: Point, end: Point, client: httpx.Client | None = None) -> tuple[int, int, list[tuple[float, float]]]:
    """Walking route -> (duration_s, distance_m, [(lon, lat), ...]). Any failure -> ValhallaError."""
    data = _post("route", {"locations": [_location(start), _location(end)], "directions_type": "none"}, client)
    try:
        trip = data["trip"]
        summary = trip["summary"]
        coords = [p for leg in trip["legs"] for p in decode_shape(leg["shape"])]
        return round(summary["time"]), round(summary["length"] * 1000), coords
    except (KeyError, TypeError, IndexError, ValueError) as exc:
        log.warning("valhalla route failed: %s", type(exc).__name__)
        raise ValhallaError(type(exc).__name__) from exc


def matrix(origin: Point, targets: list[Point], client: httpx.Client | None = None) -> list[tuple[int, int] | None]:
    """Walking time from origin to each target in one call -> [(duration_s, distance_m) or None if unreachable].
    Any failure, including a row count that does not match targets -> ValhallaError."""
    data = _post("sources_to_targets",
                 {"sources": [_location(origin)], "targets": [_location(t) for t in targets]}, client)
    try:
        row = data["sources_to_targets"][0]
        if len(row) != len(targets):
            raise ValueError("matrix row length mismatch")
        return [None if cell["time"] is None else (round(cell["time"]), round(cell["distance"] * 1000))
                for cell in row]
    except (KeyError, TypeError, IndexError, ValueError) as exc:
        log.warning("valhalla matrix failed: %s", type(exc).__name__)
        raise ValhallaError(type(exc).__name__) from exc
