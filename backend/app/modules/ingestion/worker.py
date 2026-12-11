"""Live GPS collection worker (docs/specs/2026-12-11-gps-worker-design.md).

Every few minutes: fetch the Taichung 83558 snapshot, store it in vehicle_observations
(source='api') and recompute today's stop_arrivals, in one transaction.
Run with: python -m app.modules.ingestion.worker
"""
import logging
import signal
import sys
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx
from sqlalchemy.orm import Session

from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.db.session import get_engine
from app.modules.eta.arrivals import detect_arrivals
from app.modules.ingestion.gps import insert_observations, parse_observation

log = logging.getLogger("garbagego.worker")


class FetchError(Exception):
    """The snapshot could not be used. The message is our own short reason, never response content."""


@dataclass(frozen=True)
class RoundReport:
    fetched: int
    rejected: int
    inserted: int
    arrivals: int  # today's stop_arrivals after the recompute
    seconds: float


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


def run_round(session: Session, client: httpx.Client, url: str, started_at: datetime) -> RoundReport:
    """Fetch, store new GPS as source='api', recompute today's (Taipei) arrivals, commit.
    Fetch errors happen before any write; a DB error rolls the whole round back and is re-raised."""
    start = time.perf_counter()
    records = fetch_snapshot(client, url)
    obs = [o for o in map(parse_observation, records) if o is not None]
    today = started_at.astimezone(TAIPEI).date()
    try:
        inserted = insert_observations(session, obs, collected_at=started_at, source="api")
        arrivals = detect_arrivals(session, today, today)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return RoundReport(fetched=len(records), rejected=len(records) - len(obs), inserted=inserted,
                       arrivals=arrivals, seconds=time.perf_counter() - start)


def round_once(session_factory: Callable[[], AbstractContextManager[Session]], client: httpx.Client, url: str,
               started_at: datetime) -> bool:
    """One round that never raises. Logs one line; never coordinates, location text or DB error text
    (SQLAlchemy messages carry SQL parameters, AGENTS.md §9.4)."""
    when = started_at.isoformat(timespec="minutes")
    try:
        with session_factory() as session:
            r = run_round(session, client, url, started_at)
    except FetchError as exc:
        log.warning("gps round %s failed: fetch %s", when, exc)
        return False
    except Exception as exc:
        log.warning("gps round %s failed: %s", when, type(exc).__name__)
        return False
    log.info("gps round %s fetched=%d rejected=%d inserted=%d arrivals_today=%d %.1fs",
             when, r.fetched, r.rejected, r.inserted, r.arrivals, r.seconds)
    return True


def run_forever(round_fn: Callable[[datetime], object], *, every_min: int, offset_min: int,
                now: Callable[[], datetime], wait: Callable[[float], bool]) -> None:
    """Run once now, then at each aligned time. An overrun skips to the next aligned time (no
    overlap, no catch-up). `wait(seconds)` returns True when asked to stop."""
    last = now()
    round_fn(last)
    while True:
        t = now()
        # max(): wait() may wake a little early (VM clock drift), so never schedule the same slot twice.
        target = next_run(max(t, last), every_min, offset_min)
        if wait((target - t).total_seconds()):
            return
        # Stamp the round with the real start (spec §4.2): after a host sleep it can be hours past target.
        started = now()
        round_fn(started)
        last = max(target, started)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # no extra request line per round
    settings = get_settings()
    if not settings.database_url:
        log.error("DATABASE_URL is not set")
        return 1
    engine = get_engine(settings.database_url)
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    log.info("gps worker started: every %d min at offset %d", settings.gps_poll_every_min,
             settings.gps_poll_offset_min)
    with httpx.Client(timeout=settings.gps_fetch_timeout_s) as client:
        run_forever(lambda at: round_once(lambda: Session(engine), client, settings.gps_api_url, at),
                    every_min=settings.gps_poll_every_min, offset_min=settings.gps_poll_offset_min,
                    now=lambda: datetime.now(TAIPEI), wait=stop.wait)
    log.info("gps worker stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
