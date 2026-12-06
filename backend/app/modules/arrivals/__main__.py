"""CLI for truck assignment and arrival detection (docs/specs/2026-12-06-stop-arrivals.md §7).

From backend/ (connects to HOST_DATABASE_URL, commits after each week / day):
  python -m app.modules.arrivals assign --from 2026-10-05 --to 2026-12-05   # every Monday in the range
  python -m app.modules.arrivals detect --from 2026-10-05 --to 2026-12-05   # every day, delete then insert
  python -m app.modules.arrivals detect --today                              # live: recompute today
"""
import argparse
import sys
import time
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.clock import TAIPEI


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # exit code 2 with usage, but as an exception run_cli can turn into a return value
        self.print_usage(sys.stderr)
        raise ValueError(message)


def _parser() -> argparse.ArgumentParser:
    p = _Parser(prog="python -m app.modules.arrivals")
    sub = p.add_subparsers(dest="command", required=True, parser_class=_Parser)
    a = sub.add_parser("assign", help="truck assignment for every Monday in the range")
    a.add_argument("--from", dest="date_from", type=date.fromisoformat, required=True)
    a.add_argument("--to", dest="date_to", type=date.fromisoformat, required=True)
    d = sub.add_parser("detect", help="arrival detection for every day in the range, or today")
    d.add_argument("--from", dest="date_from", type=date.fromisoformat)
    d.add_argument("--to", dest="date_to", type=date.fromisoformat)
    d.add_argument("--today", action="store_true")
    return p


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = _parser()
    args = p.parse_args(argv)
    if args.command == "detect":
        if args.today == (args.date_from is not None or args.date_to is not None):
            p.error("use either --today or --from/--to")
        if not args.today and (args.date_from is None or args.date_to is None):
            p.error("--from and --to are both required")
    else:
        args.today = False
    if not args.today and args.date_from > args.date_to:
        p.error("--from is after --to")
    return args


def mondays(start: date, end: date) -> list[date]:
    first = start + timedelta(days=(7 - start.weekday()) % 7)
    return [first + timedelta(weeks=i) for i in range((end - first).days // 7 + 1)] if first <= end else []


def run_cli(argv: list[str]) -> int:
    try:
        args = parse_args(argv)
    except (ValueError, SystemExit):
        return 2
    from app.core.config import get_settings
    from app.db.session import get_engine
    from app.modules.arrivals import service
    from app.modules.arrivals.calendar import load_no_collection_days

    settings = get_settings()
    if not settings.host_database_url:
        print("HOST_DATABASE_URL is not set")
        return 1
    no_days = load_no_collection_days()
    with Session(get_engine(settings.host_database_url)) as session:
        if args.command == "assign":
            for m in mondays(args.date_from, args.date_to):
                t0 = time.time()
                r = service.assign_week(session, m, settings, no_days)
                session.commit()
                print(f"assign {m}: {r.stop_weekdays} stop-weekdays, route {r.route} "
                      f"({r.route / max(r.stop_weekdays, 1):.1%}), history GPS days {r.window_dates}, {time.time() - t0:.0f}s")
            return 0
        now = datetime.now(TAIPEI)
        days = [now.date()] if args.today else [args.date_from + timedelta(days=i)
                                                for i in range((args.date_to - args.date_from).days + 1)]
        for d in days:
            t0 = time.time()
            r = service.detect_day(session, d, settings, no_days, now=now if args.today else None)
            session.commit()
            if r.skipped_reason:
                print(f"detect {d}: skipped (listed: {r.skipped_reason})")
            elif r.low_rate:
                print(f"detect {d}: NOT WRITTEN - arrival rate below {settings.no_collection_rate_max:.0%} over "
                      f"{r.judged_slots} ended slots; looks like no street collection OR missing GPS; check GPS first, then add it to "
                      f"no_street_collection_days.csv")
            else:
                print(f"detect {d}: {r.arrivals}/{r.slots} slots ({r.arrivals / max(r.slots, 1):.1%}), "
                      f"{time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))
