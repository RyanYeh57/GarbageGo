"""Weekly truck assignment and daily arrival detection. Spec: docs/specs/2026-12-06-stop-arrivals.md."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.clock import TAIPEI
from app.core.config import Settings
from app.modules.arrivals import repo
from app.modules.arrivals.assign import choose_car, route_trucks
from app.modules.arrivals.calendar import is_low_collection_day
from app.modules.arrivals.detect import first_pass, to_xy


@dataclass
class AssignReport:
    valid_from: date
    window_dates: int = 0
    stop_weekdays: int = 0
    route: int = 0


@dataclass
class DetectReport:
    service_date: date
    slots: int = 0
    arrivals: int = 0
    judged_slots: int = 0          # slots whose window had ended (the low-rate check uses only these)
    skipped_reason: str | None = None
    low_rate: bool = False         # looked like no street collection: nothing written, confirm and add to the list


def _isodow_to_day_index(settings: Settings) -> dict[int, int]:
    return {iso: di for di, iso in settings.schedule_day_index_to_iso_weekday.items()}


def assign_week(session: Session, monday: date, settings: Settings, no_collection_days: dict[date, str]) -> AssignReport:
    """Assignments valid from `monday`, from GPS of the assign_history_days before it only."""
    start = monday - timedelta(days=settings.assign_history_days)
    excluded = {d for d in no_collection_days if start <= d < monday}
    usable = repo.gps_dates(session, start, monday) - excluded
    window_days = defaultdict(int)
    for d in usable:
        window_days[d.isoweekday()] += 1

    seen = repo.stop_days_seen(session, start, monday, excluded, _isodow_to_day_index(settings),
                               settings.arrival_radius_m, settings.arrival_window_min, settings.arrival_max_gap_min)
    days_at = {(r.stop_id, int(r.isodow), r.car): r.days for r in seen}
    route_counts: dict[tuple[str, int, str], int] = defaultdict(int)
    for r in seen:
        route_counts[(r.plate, int(r.isodow), r.car)] += r.days
    rt = route_trucks(route_counts)

    report = AssignReport(valid_from=monday, window_dates=len(usable))
    rows = []
    for iso, di in _isodow_to_day_index(settings).items():
        for slot in repo.slots_for_date(session, di):
            route_car = rt.get((slot.plate, iso))
            a = choose_car(slot.plate, route_car,
                           plate_days=days_at.get((slot.stop_id, iso, slot.plate), 0),
                           route_days=days_at.get((slot.stop_id, iso, route_car), 0) if route_car else 0,
                           window_days=window_days[iso], share_min=settings.assign_plate_share_min)
            rows.append(dict(stop_id=slot.stop_id, weekday=iso, valid_from=monday, car=a.car, car_source=a.car_source,
                             plate_car=slot.plate, evidence_days=a.evidence_days, window_days=window_days[iso]))
            report.route += a.car_source == "route"
    report.stop_weekdays = len(rows)
    repo.replace_assignments(session, monday, rows)
    return report


def detect_day(session: Session, d: date, settings: Settings, no_collection_days: dict[date, str],
               now: datetime | None = None) -> DetectReport:
    """Recompute arrivals of one service date (delete, then insert). `now` (live mode) limits the low-rate
    check to slots whose window has already ended."""
    report = DetectReport(service_date=d)
    if d in no_collection_days:
        report.skipped_reason = no_collection_days[d]
        repo.replace_arrivals(session, d, [])
        return report

    iso = d.isoweekday()
    slots = repo.slots_for_date(session, _isodow_to_day_index(settings)[iso])
    assigned = repo.assignments_for(session, iso, d)
    car_of = {s.stop_id: assigned.get(s.stop_id, (s.plate, "plate")) for s in slots}
    fixes = repo.fixes_for_day(session, d, {c for c, _ in car_of.values()})
    win = timedelta(minutes=settings.arrival_window_min)
    cutoff = (now or repo.day_start(d + timedelta(days=2))).timestamp()

    rows = []
    judged_hits = 0
    for s in slots:
        car, source = car_of[s.stop_id]
        w0 = datetime.combine(d, s.start, tzinfo=TAIPEI) - win
        w1 = datetime.combine(d, s.end, tzinfo=TAIPEI) + win
        ended = w1.timestamp() <= cutoff
        report.judged_slots += ended
        p = first_pass(fixes.get(car, []), to_xy(s.lon, s.lat), (w0.timestamp(), w1.timestamp()),
                       radius_m=settings.arrival_radius_m, max_gap_s=settings.arrival_max_gap_min * 60,
                       pass_sep_s=settings.arrival_pass_sep_min * 60)
        if p is None:
            continue
        judged_hits += ended
        rows.append(dict(stop_id=s.stop_id, car=car, service_date=d, car_source=source, method=p.method,
                         arrived_at=datetime.fromtimestamp(p.arrived_at, TAIPEI),
                         evidence_at=datetime.fromtimestamp(p.evidence_at, TAIPEI),
                         min_dist_m=round(p.min_dist_m, 1), n_passes=p.n_passes))

    report.slots = len(slots)
    if is_low_collection_day(report.judged_slots, judged_hits, settings.no_collection_rate_max):
        report.low_rate = True
        repo.replace_arrivals(session, d, [])
        return report
    report.arrivals = len(rows)
    repo.replace_arrivals(session, d, rows)
    return report
