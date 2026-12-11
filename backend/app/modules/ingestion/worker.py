"""Live GPS collection worker (docs/specs/2026-12-11-gps-worker-design.md).

Every few minutes: fetch the Taichung 83558 snapshot, store it in vehicle_observations
(source='api') and recompute today's stop_arrivals, in one transaction.
Run with: python -m app.modules.ingestion.worker
"""
from datetime import datetime, timedelta

import httpx


class FetchError(Exception):
    """The snapshot could not be used. The message is our own short reason, never response content."""


def next_run(after: datetime, every_min: int, offset_min: int) -> datetime:
    """Smallest time strictly after `after` whose minute % every_min == offset_min (seconds 0)."""
    t = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    while t.minute % every_min != offset_min:
        t += timedelta(minutes=1)
    return t


def fetch_snapshot(client: httpx.Client, url: str) -> list:
    """GET the snapshot array once, no retry. Timeout, HTTP error, bad JSON or non-array -> FetchError."""
    try:
        response = client.get(url)
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as exc:
        raise FetchError(f"HTTP {exc.response.status_code}") from exc
    except httpx.HTTPError as exc:
        raise FetchError(type(exc).__name__) from exc
    except ValueError as exc:
        raise FetchError("bad JSON") from exc
    if not isinstance(data, list):
        raise FetchError("not an array")
    return data
