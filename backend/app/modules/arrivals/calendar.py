"""Days without street collection (pure). Spec: docs/specs/2026-12-06-stop-arrivals.md §5."""
import csv
from datetime import date
from pathlib import Path

DEFAULT_LIST = Path(__file__).with_name("no_street_collection_days.csv")
COLUMNS = {"date", "reason", "source"}


def load_no_collection_days(path: Path | None = None) -> dict[date, str]:
    """date -> reason. Missing columns or a date not in YYYY-MM-DD -> ValueError."""
    path = Path(path) if path else DEFAULT_LIST
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path.name}: missing columns {sorted(missing)}")
        return {date.fromisoformat(r["date"]): r["reason"] for r in reader}


def is_low_collection_day(n_slots: int, n_arrivals: int, rate_max: float, min_slots: int = 1000) -> bool:
    """City-wide arrival rate below rate_max looks like no street collection (holiday, typhoon).
    Days with fewer than min_slots slots are not judged."""
    return n_slots >= min_slots and n_arrivals / n_slots < rate_max
