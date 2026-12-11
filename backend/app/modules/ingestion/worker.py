"""Live GPS collection worker (docs/specs/2026-12-11-gps-worker-design.md).

Every few minutes: fetch the Taichung 83558 snapshot, store it in vehicle_observations
(source='api') and recompute today's stop_arrivals, in one transaction.
Run with: python -m app.modules.ingestion.worker
"""
from datetime import datetime, timedelta


def next_run(after: datetime, every_min: int, offset_min: int) -> datetime:
    """Smallest time strictly after `after` whose minute % every_min == offset_min (seconds 0)."""
    t = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    while t.minute % every_min != offset_min:
        t += timedelta(minutes=1)
    return t
