"""Recommendation catch-rate evaluation (docs/specs/2026-12-15-recommendation-catch-rate-design.md).

Replays past days: a simulated user near a stop asks shortly before its slot, each method recommends using
only what was known at that time, and the detected arrival (stop_arrivals) says whether the walk made it.

CLI (HOST_DATABASE_URL, read-only):
    python -m app.modules.recommendation.evaluate [--sample 5000] [--seed 42] [--workers 8] [--out PATH]
                                                  [--from YYYY-MM-DD] [--to YYYY-MM-DD]
History is cut at --from. Development range: --from 2026-10-24 --to 2026-11-06 (program check only);
test range: --from 2026-11-07 --to 2026-11-19, run once.
"""
import argparse
import math
import random
import statistics
import sys
import time as clock
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Literal, NamedTuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.schemas import StopCandidate, WasteKind
from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.modules.eta.arrivals import day_indexes
from app.modules.eta.evaluate import TEST_START, load_answers, split_by_day
from app.modules.gis import service as gis
from app.modules.gis.service import EARTH_RADIUS_M, VISIBLE
from app.modules.recommendation.service import EtaOptions, recommend

Outcome = Literal["caught", "missed", "unknown"]

OFFSET_M = (100, 400)  # simulated user distance from the anchor stop
LEAD_MIN = (0, 60)  # question time = anchor slot start minus this many minutes
RADIUS_M = 500  # same as recommend()'s default
EARLIEST_START = time(1, 0)  # earlier slots minus 60 min would fall on the previous date
MIN_DAY_ARRIVALS = 1000  # dates with fewer detected arrivals are partial GPS days: no questions
DEFAULT_SAMPLE = 5000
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


@dataclass
class Report:
    questions: int
    per_day: dict[date, int]
    scores: dict[str, MethodScore]
    cis: dict[str, tuple[float, float] | None]


def _report(results: list[QuestionResult]) -> Report:
    per_day = dict(sorted(Counter(r.service_date for r in results).items()))
    return Report(len(results), per_day, summarize(results),
                  {name: bootstrap_ci(results, stat) for name, stat in CI_STATS.items()})


def evaluate(session: Session, sample: int = DEFAULT_SAMPLE, seed: int = 42, start: date = TEST_START,
             end: date | None = None) -> Report:
    questions = make_questions(load_anchors(session, start, end), sample, seed)
    return _report(ask(session, questions, load_truth(session, start, end), start))


def _ask_chunk(job: tuple[str, list[Question], date, date | None]) -> list[QuestionResult]:
    """One worker process: its own engine and read-only session."""
    from app.db.session import get_engine

    url, questions, start, end = job
    with Session(get_engine(url)) as session:
        results = ask(session, questions, load_truth(session, start, end), start)
        session.rollback()
    return results


def evaluate_parallel(url: str, sample: int, seed: int, workers: int, start: date = TEST_START,
                      end: date | None = None) -> Report:
    from app.db.session import get_engine

    with Session(get_engine(url)) as session:
        questions = make_questions(load_anchors(session, start, end), sample, seed)
    chunks = split_by_day(questions, workers)
    with ProcessPoolExecutor(len(chunks)) as pool:
        parts = list(pool.map(_ask_chunk, [(url, c, start, end) for c in chunks]))
    return _report([r for part in parts for r in part])


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.1f}%"


def _ci(x: tuple[float, float] | None) -> str:
    return "—" if x is None else f"{x[0] * 100:.1f}%～{x[1] * 100:.1f}%"


def _min(x: float | None) -> str:
    return "—" if x is None else f"{x:.1f}"


def render(report: Report, command: str) -> str:
    days = list(report.per_day)
    span = f"{days[0].isoformat()} ～ {days[-1].isoformat()}（{len(days)} 天）" if days else "無"
    lines = [f"指令：`{command}`", "", f"題數：{report.questions:,}（日期 {span}）", "", "## 各方法", "",
             "| 方法 | 回答率 | 95% 區間 | 趕上率 | 95% 區間 | 誤判率 | 有推薦但不知道 | 備案救回率 | 錯失率 | "
             "等多久 中位數／P90（分） | 走多久 中位數（分） |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for m in METHODS:
        s = report.scores[m]
        lines.append(f"| {m} | {_pct(s.answer_rate)} | {_ci(report.cis[f'{m}.answer_rate'])} | {_pct(s.catch_rate)} | "
                     f"{_ci(report.cis[f'{m}.catch_rate'])} | {_pct(s.false_go_rate)} | {s.unknown:,} | "
                     f"{_pct(s.backup_rate)} | {_pct(s.missed_opportunity_rate)} | "
                     f"{_min(s.wait_median)}／{_min(s.wait_p90)} | {_min(s.walk_median_min)} |")
    full, nearest = report.scores["full"], report.scores["nearest"]
    diff = (None if full.catch_rate is None or nearest.catch_rate is None
            else (full.catch_rate - nearest.catch_rate) * 100)
    lines += ["", "## 理想上限", "",
              f"半徑 {RADIUS_M} m 內至少有 1 個點趕得上：{full.catchable:,} 題（{_pct(full.ceiling_rate)}）", "",
              "## full 比 nearest", "",
              f"趕上率差：{'—' if diff is None else f'{diff:+.1f} 個百分點'}"
              f"（95% 區間 {_ci(report.cis['full-nearest.catch_rate'])}）", "",
              "## full 依主推薦的 ETA 狀態", "", "| status | 有答案 | 趕上 | 趕上率 |", "|---|---|---|---|"]
    for status, (caught, known) in sorted(full.by_status.items()):
        lines.append(f"| {status} | {known:,} | {caught:,} | {_pct(_ratio(caught, known))} |")
    lines += ["", "## 每天題數", "", "| 日期 | 題數 |", "|---|---|"]
    lines += [f"| {d.isoformat()} | {n:,} |" for d, n in report.per_day.items()]
    return "\n".join(lines) + "\n"


def run_cli(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m app.modules.recommendation.evaluate")
    p.add_argument("--sample", type=int, default=DEFAULT_SAMPLE, help="number of questions")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--out")
    p.add_argument("--from", dest="start", type=date.fromisoformat, default=TEST_START,
                   help="first service date; history is cut here (default 2026-11-07)")
    p.add_argument("--to", dest="end", type=date.fromisoformat, default=None,
                   help="last service date, inclusive (default: no upper bound)")
    a = p.parse_args(argv)

    from app.db.session import get_engine

    url = get_settings().host_database_url
    if not url:
        print("HOST_DATABASE_URL is not set")
        return 1
    started = clock.monotonic()
    if a.workers > 1:
        report = evaluate_parallel(url, a.sample, a.seed, a.workers, a.start, a.end)
    else:
        with Session(get_engine(url)) as session:
            report = evaluate(session, a.sample, a.seed, a.start, a.end)
            session.rollback()
    body = render(report, ("python -m app.modules.recommendation.evaluate " + " ".join(argv)).strip())
    print(body)
    print(f"{clock.monotonic() - started:.0f} s")
    if a.out:
        Path(a.out).write_text(body, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))
