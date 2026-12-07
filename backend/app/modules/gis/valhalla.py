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


def route(start: Point, end: Point, client: httpx.Client | None = None) -> tuple[int, int, list[tuple[float, float]]]:
    """Walking route -> (duration_s, distance_m, [(lon, lat), ...]). Any failure -> ValhallaError."""
    body = {
        "locations": [{"lat": start[0], "lon": start[1]}, {"lat": end[0], "lon": end[1]}],
        "costing": "pedestrian",
        "units": "kilometers",
        "directions_type": "none",
    }
    try:
        with client or httpx.Client(timeout=TIMEOUT_S) as http:
            response = http.post(f"{get_settings().valhalla_url}/route", json=body)
            response.raise_for_status()
            trip = response.json()["trip"]
            summary = trip["summary"]
            coords = [p for leg in trip["legs"] for p in decode_shape(leg["shape"])]
            return round(summary["time"]), round(summary["length"] * 1000), coords
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as exc:
        # Log the error type only: the coordinates are the user's location (AGENTS.md §9.4).
        log.warning("valhalla route failed: %s", type(exc).__name__)
        raise ValhallaError(type(exc).__name__) from exc
