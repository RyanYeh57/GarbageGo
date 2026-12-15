"""Recommendation catch-rate evaluation (docs/specs/2026-12-15-recommendation-catch-rate-design.md).

Replays past days: a simulated user near a stop asks shortly before its slot, each method recommends using
only what was known at that time, and the detected arrival (stop_arrivals) says whether the walk made it.
"""
import math
import random
import statistics
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Literal, NamedTuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.schemas import StopCandidate, WasteKind
from app.core.clock import TAIPEI
from app.modules.eta.arrivals import day_indexes
from app.modules.eta.evaluate import load_answers
from app.modules.gis import service as gis
from app.modules.gis.service import EARTH_RADIUS_M, VISIBLE
from app.modules.recommendation.service import EtaOptions, recommend

Outcome = Literal["caught", "missed", "unknown"]

OFFSET_M = (100, 400)  # simulated user distance from the anchor stop
LEAD_MIN = (0, 60)  # question time = anchor slot start minus this many minutes
RADIUS_M = 500  # same as recommend()'s default
EARLIEST_START = time(1, 0)  # earlier slots minus 60 min would fall on the previous date
MIN_DAY_ARRIVALS = 1000  # dates with fewer detected arrivals are partial GPS days: no questions
METHODS = ("nearest", "schedule", "history", "full")
ETA_CONFIGS = {"schedule": (False, False), "history": (True, False), "full": (True, True)}  # (history, live)

DAYS_SQL = text("""SELECT service_date FROM stop_arrivals
    WHERE service_date >= :start AND (CAST(:end AS date) IS NULL OR service_date <= :end)
    GROUP BY service_date HAVING count(*) >= :min_arrivals ORDER BY service_date""")
ANCHORS_SQL = text(f"""
SELECT s.id, ST_Y(s.geom) AS lat, ST_X(s.geom) AS lon, sc.start_time
FROM collection_stops s
JOIN collection_schedules sc
  ON sc.stop_id = s.id AND sc.kind = 'general' AND sc.day_index = ANY(:day_indexes)
WHERE {VISIBLE} AND sc.start_time >= :earliest
ORDER BY s.id, sc.start_time
""")


class Anchor(NamedTuple):
    stop_id: int
    lat: float
    lon: float
    service_date: date
    start: datetime  # slot start, Taipei


class Question(NamedTuple):
    service_date: date
    lat: float
    lon: float
    at: datetime


def offset_point(lat: float, lon: float, distance_m: float, bearing_deg: float) -> tuple[float, float]:
    """Point distance_m away from (lat, lon) along bearing_deg (spherical destination formula)."""
    d = distance_m / EARTH_RADIUS_M
    b, p1, l1 = math.radians(bearing_deg), math.radians(lat), math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), math.degrees(l2)


def make_questions(anchors: list[Anchor], n: int, seed: int) -> list[Question]:
    rng = random.Random(seed)
    questions = []
    for _ in range(n):
        a = rng.choice(anchors)
        lat, lon = offset_point(a.lat, a.lon, rng.uniform(*OFFSET_M), rng.uniform(0, 360))
        at = (a.start - timedelta(minutes=rng.randint(*LEAD_MIN))).replace(second=0, microsecond=0)
        questions.append(Question(a.service_date, lat, lon, at))
    return questions


def judge(arrivals: list[datetime], user_at: datetime) -> tuple[Outcome, float | None]:
    """caught (with minutes waited for the first arrival at or after user_at), missed, or unknown (no record)."""
    if not arrivals:
        return "unknown", None
    later = [a for a in arrivals if a >= user_at]
    if not later:
        return "missed", None
    return "caught", (min(later) - user_at).total_seconds() / 60


def nearest_pick(stops: list[StopCandidate], at: datetime) -> StopCandidate | None:
    """The `nearest` baseline: first stop (stops come nearest first) with a general slot not yet ended at `at`."""
    day = at.astimezone(TAIPEI).date()
    for s in stops:
        if any(slot.kind is WasteKind.general and at <= datetime.combine(day, slot.end, TAIPEI)
               for slot in s.today_slots):
            return s
    return None


Truth = dict[tuple[int, date], list[datetime]]


@dataclass(frozen=True)
class Pick:
    """One method's answer to one question."""
    outcome: Outcome | None  # None: no primary recommendation
    status: str | None  # primary's ETA status; None for `nearest`
    walk_s: int | None
    wait_min: float | None  # caught only
    backup_caught: bool


@dataclass(frozen=True)
class QuestionResult:
    service_date: date
    catchable: bool  # some stop within RADIUS_M (any count) would have been caught
    picks: dict[str, Pick]


NO_PICK = Pick(None, None, None, None, False)


def load_anchors(session: Session, start: date, end: date | None) -> list[Anchor]:
    """Visible stops with a general slot (starting at EARLIEST_START or later) on every date in range
    that has at least MIN_DAY_ARRIVALS detected arrivals."""
    days = session.execute(DAYS_SQL, {"start": start, "end": end, "min_arrivals": MIN_DAY_ARRIVALS}).scalars()
    anchors = []
    for day in days:
        rows = session.execute(ANCHORS_SQL, {"day_indexes": day_indexes(day), "earliest": EARLIEST_START})
        anchors += [Anchor(r.id, r.lat, r.lon, day, datetime.combine(day, r.start_time, TAIPEI)) for r in rows]
    return anchors


def load_truth(session: Session, start: date, end: date | None) -> Truth:
    truth: Truth = defaultdict(list)
    for a in load_answers(session, start=start, end=end):
        truth[(a.stop_id, a.service_date)].append(a.arrived_at)
    return dict(truth)


def ask_one(session: Session, q: Question, truth: Truth, history_before: date) -> QuestionResult:
    """All four methods on one question; every walk is the straight-line estimate."""
    origin = (q.lat, q.lon)

    def outcome(stop_id: int, walk_s: int) -> tuple[Outcome, float | None]:
        return judge(truth.get((stop_id, q.service_date), []), q.at + timedelta(seconds=walk_s))

    stops = gis.find_nearby_stops(session, q.lat, q.lon, RADIUS_M, q.at, limit=None)
    general = {s.id: (s.lat, s.lon) for s in stops if any(t.kind is WasteKind.general for t in s.today_slots)}
    walks = gis.straight_walk(origin, general)
    catchable = any(outcome(i, w.duration_s)[0] == "caught" for i, w in walks.items())

    picks: dict[str, Pick] = {}
    near = nearest_pick(stops[:gis.MAX_NEARBY], q.at)  # what recommend() and the app see
    if near is None:
        picks["nearest"] = NO_PICK
    else:
        walk_s = gis.straight_walk(origin, {near.id: (near.lat, near.lon)})[near.id].duration_s
        result, wait = outcome(near.id, walk_s)
        picks["nearest"] = Pick(result, None, walk_s, wait, False)

    for name, (use_history, use_live) in ETA_CONFIGS.items():
        options = EtaOptions(history_before=history_before, use_history=use_history, use_live=use_live,
                             redetect_today=True)
        r = recommend(session, q.lat, q.lon, q.at, eta_options=options, walk_fn=gis.straight_walk)
        if r.primary is None:
            picks[name] = NO_PICK
            continue
        result, wait = outcome(r.primary.stop.id, r.primary.walk.duration_s)
        backup = any(outcome(b.stop.id, b.walk.duration_s)[0] == "caught" for b in r.alternatives)
        picks[name] = Pick(result, r.primary.eta.status.value, r.primary.walk.duration_s, wait, backup)
    return QuestionResult(q.service_date, catchable, picks)


def ask(session: Session, questions: list[Question], truth: Truth, history_before: date) -> list[QuestionResult]:
    return [ask_one(session, q, truth, history_before) for q in questions]


def _ratio(n: int, total: int) -> float | None:
    return n / total if total else None


def _p90(values: list[float]) -> float | None:
    if len(values) < 2:
        return values[0] if values else None
    return statistics.quantiles(values, n=10, method="inclusive")[-1]


@dataclass
class MethodScore:
    questions: int = 0
    answered: int = 0  # gave a primary
    known: int = 0  # primary with a detected arrival that day
    caught: int = 0
    unknown: int = 0
    missed: int = 0
    backup_rescued: int = 0  # missed primary, some backup caught
    no_answer: int = 0
    no_answer_catchable: int = 0
    catchable: int = 0
    wait_median: float | None = None
    wait_p90: float | None = None
    walk_median_min: float | None = None
    by_status: dict[str, tuple[int, int]] = field(default_factory=dict)  # status -> (caught, known)

    @property
    def answer_rate(self) -> float | None:
        return _ratio(self.answered, self.questions)

    @property
    def catch_rate(self) -> float | None:
        return _ratio(self.caught, self.known)

    @property
    def false_go_rate(self) -> float | None:
        return _ratio(self.missed, self.known)

    @property
    def backup_rate(self) -> float | None:
        return _ratio(self.backup_rescued, self.missed)

    @property
    def missed_opportunity_rate(self) -> float | None:
        return _ratio(self.no_answer_catchable, self.no_answer)

    @property
    def ceiling_rate(self) -> float | None:
        return _ratio(self.catchable, self.questions)


def score(results: list[QuestionResult], method: str) -> MethodScore:
    s = MethodScore(questions=len(results))
    waits, walks, status = [], [], defaultdict(lambda: [0, 0])
    for r in results:
        p = r.picks[method]
        s.catchable += r.catchable
        if p.outcome is None:
            s.no_answer += 1
            s.no_answer_catchable += r.catchable
            continue
        s.answered += 1
        walks.append(p.walk_s / 60)
        if p.outcome == "unknown":
            s.unknown += 1
            continue
        s.known += 1
        status[p.status][1] += 1
        if p.outcome == "caught":
            s.caught += 1
            status[p.status][0] += 1
            waits.append(p.wait_min)
        else:
            s.missed += 1
            s.backup_rescued += p.backup_caught
    s.wait_median = statistics.median(waits) if waits else None
    s.wait_p90 = _p90(waits)
    s.walk_median_min = statistics.median(walks) if walks else None
    s.by_status = {k: (v[0], v[1]) for k, v in status.items()}
    return s


def summarize(results: list[QuestionResult]) -> dict[str, MethodScore]:
    return {m: score(results, m) for m in METHODS}


def _answer_rate(method: str) -> Callable[[list[QuestionResult]], float | None]:
    return lambda rs: _ratio(sum(r.picks[method].outcome is not None for r in rs), len(rs))


def _catch_rate(method: str) -> Callable[[list[QuestionResult]], float | None]:
    def rate(rs: list[QuestionResult]) -> float | None:
        outcomes = [r.picks[method].outcome for r in rs]
        return _ratio(outcomes.count("caught"), outcomes.count("caught") + outcomes.count("missed"))
    return rate


def _catch_diff(a: str, b: str) -> Callable[[list[QuestionResult]], float | None]:
    def diff(rs: list[QuestionResult]) -> float | None:
        x, y = _catch_rate(a)(rs), _catch_rate(b)(rs)
        return None if x is None or y is None else x - y
    return diff


CI_STATS: dict[str, Callable[[list[QuestionResult]], float | None]] = {
    **{f"{m}.answer_rate": _answer_rate(m) for m in METHODS},
    **{f"{m}.catch_rate": _catch_rate(m) for m in METHODS},
    "full-nearest.catch_rate": _catch_diff("full", "nearest"),
}


def bootstrap_ci(results: list[QuestionResult], stat: Callable[[list[QuestionResult]], float | None],
                 n: int = 1000, seed: int = 42) -> tuple[float, float] | None:
    """95% interval from resampling whole service dates with replacement (questions on one date are
    correlated). Resamples where stat is None are skipped; None when all are."""
    by_day: dict[date, list[QuestionResult]] = defaultdict(list)
    for r in results:
        by_day[r.service_date].append(r)
    days = sorted(by_day)
    rng = random.Random(seed)
    values = []
    for _ in range(n):
        v = stat([r for _ in days for r in by_day[rng.choice(days)]])
        if v is not None:
            values.append(v)
    if not values:
        return None
    if len(values) == 1:
        return values[0], values[0]
    cuts = statistics.quantiles(values, n=40, method="inclusive")
    return cuts[0], cuts[-1]
