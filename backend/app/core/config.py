"""Settings read from environment variables, falling back to the repo-root .env file."""
import os
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def load_dotenv(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines; skip blanks and comments. Missing file -> {}."""
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


@dataclass(frozen=True)
class Settings:
    database_url: str = ""
    host_database_url: str = ""
    test_database_url: str = ""
    # Walking routes. Public FOSSGIS server; point at a self-hosted Valhalla if it is too slow.
    valhalla_url: str = "https://valhalla1.openstreetmap.de"
    # Live GPS worker (docs/specs/2026-12-11-gps-worker-design.md §4.5): Taichung 83558, no key needed.
    gps_api_url: str = ("https://newdatacenter.taichung.gov.tw/api/v1/no-auth/resource.download"
                        "?rid=c923ad20-2ec6-43b9-b3ab-54527e99f7bc")
    gps_poll_every_min: int = 5
    gps_poll_offset_min: int = 2  # run at :02, :07, ... (snapshots land ~2 min after :00, :05)
    gps_fetch_timeout_s: float = 10
    # 84004 d1..d7 -> ISO weekday (1 = Monday). Checked with GPS in plan Task 6:
    # d1..d7 = Monday..Sunday (docs/research/opendata-api-check.md §10).
    schedule_day_index_to_iso_weekday: dict[int, int] = field(
        default_factory=lambda: {i: i for i in range(1, 8)}
    )
    # No street collection on national holidays; 84004 has no holiday timetable
    # (backend-architecture.md §1). 2026 list from the EPB notice; add 2027 when announced.
    national_holidays: frozenset[date] = field(
        default_factory=lambda: frozenset(
            date(2026, m, d) for m, d in [(1, 1), (2, 17), (2, 19), (2, 28), (4, 4), (5, 1), (6, 19),
                                          (9, 25), (9, 28), (10, 10), (12, 25)]
        )
    )
    # ETA (docs/specs/2026-12-07-eta-design.md). Tune on the development period only (DESIGN.md §8.1).
    arrival_radius_m: float = 100  # stop-to-GPS-segment distance that counts as an arrival
    arrival_window_before_min: int = 60  # GPS searched from slot start - 60 min ...
    arrival_window_after_min: int = 90  # ... to slot end + 90 min
    # Only a pass between slot start - 30 min and slot end + 45 min counts as an arrival
    # (docs/specs/2026-12-08-eta-passed-window-design.md §4).
    arrival_pass_before_min: int = 30
    arrival_pass_after_min: int = 45
    max_ping_gap_min: int = 15  # pings further apart are not linked into a segment
    live_gps_max_age_min: int = 15  # newer GPS -> live, older -> stale
    history_min_records: int = 3
    history_weeks: int = 8
    # maybe_passed (docs/specs/2026-12-08-eta-maybe-passed-design.md §5.5): stop_arrivals.early_pass_at is
    # the pass a live worker saw this many minutes before the day's arrival.
    habit_gap_min: int = 10
    # A "habit" stop: enough history, and a large enough share of it had an early pass
    # (docs/specs/2026-12-08-eta-maybe-passed-design.md §5.5, §6).
    habit_min_records: int = 4
    habit_rate_min: float = 0.25
    habit_hold_min: int = 10  # minutes a habit stop keeps maybe_passed before turning passed
    # Development-period calibration (docs/research/eta-arrivals.md §4, 2026-12-08, 229,322 arrivals,
    # slot pass window -30/+45; was -16/+23 under the old rule).
    schedule_offset_low_min: int = -9  # P10 of (arrival - slot start)
    schedule_offset_high_min: int = 9  # P90 of (arrival - slot end)
    delay_max_records: int = 3  # today's arrivals used for the delay median
    delay_window_min: int = 60  # ... and only those within the last 60 min
    # /chat day_schedule (docs/specs/2026-12-17-chat-day-schedule-design.md §6): first day with arrivals
    # in the DB (checked 2026-12-17), and how many days ahead an estimate is still worth giving.
    day_schedule_earliest: date = date(2026, 10, 5)
    day_schedule_future_days: int = 7
    # Recommendation (docs/specs/2026-12-08-recommendation-design.md).
    recommend_buffer_s: int = 180  # safety buffer in slack (§5); architect may tune
    recommend_max_walk_targets: int = 10  # nearest open stops sent to the Valhalla matrix (§4)
    # Chat (docs/specs/2026-12-08-chat-design.md §8). Empty key -> the SDK looks for its own credentials.
    anthropic_api_key: str = field(default="", repr=False)
    chat_model: str = "claude-haiku-5-5"  # p1-tech-selection.md D4
    chat_effort: str = "low"
    chat_max_tokens: int = 4096  # thinking counts toward this
    chat_max_tool_rounds: int = 3
    chat_timeout_s: float = 15.0  # per Claude call
    chat_max_retries: int = 1
    chat_rate_limit_per_min: int = 10  # whole site (backend-architecture.md §5)


@lru_cache
def get_settings() -> Settings:
    env = {**load_dotenv(REPO_ROOT / ".env"), **os.environ}
    return Settings(
        database_url=env.get("DATABASE_URL", ""),
        host_database_url=env.get("HOST_DATABASE_URL", ""),
        test_database_url=env.get("TEST_DATABASE_URL", ""),
        anthropic_api_key=env.get("ANTHROPIC_API_KEY", ""),
        **({"valhalla_url": env["VALHALLA_URL"].rstrip("/")} if env.get("VALHALLA_URL") else {}),
    )
