"""ETA evaluation (docs/specs/2026-12-07-eta-design.md §4.6, docs/specs/2026-12-08-eta-maybe-passed-design.md §7).

Answers: arrivals detected on service dates in [--from, --to]; --from defaults to the test period start
2026-11-07 and --to to no upper bound. Each is asked 10, 30 and 60 minutes before
it happened (rounded down to the minute so questions at the same minute share one query), with three
configurations. History is cut at --from, so nothing from the answer range feeds the baselines.
The answer is the day's arrival from the backfill (the counted pass closest in time to the slot), but each
question re-detects today's arrivals from GPS observed up to the question time, as a live worker would: an
earlier counted pass makes the reply passed (false passed).
Each answer is also asked 10 and 30 minutes after it happened: a reply that is neither passed nor maybe_passed
is a missed passed (the truck has gone, but the user is still told to wait); maybe_passed is counted apart.

CLI (HOST_DATABASE_URL, read-only):
    python -m app.modules.eta.evaluate [--sample N] [--seed 42] [--workers 8] [--out PATH] [--charts DIR]
                                       [--from YYYY-MM-DD] [--to YYYY-MM-DD]
--workers splits the questions by service date over that many processes (same answers, same scores).
Development range: --from 2026-10-24 --to 2026-11-06.
"""
import argparse
import math
import random
import sys
import time as clock
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.schemas import EtaEstimate, EtaStatus
from app.modules.eta.charts import by_lead_svg, error_cdf_svg
from app.modules.eta.service import estimate_many

TEST_START = date(2026, 11, 7)
LEADS_MIN = (10, 30, 60)
AFTER_MIN = (10, 30)  # missed passed: asked this long after the arrival
CONFIGS = {"schedule": (False, False), "history": (True, False), "full": (True, True)}  # (history, live)
ANSWERS_SQL = text("SELECT stop_id, arrived_at, service_date FROM stop_arrivals "
                   "WHERE service_date >= :start AND (CAST(:end AS date) IS NULL OR service_date <= :end) "
                   "ORDER BY id")


@dataclass
class Score:
    asked: int
    answered: int
    false_passed: int
    maybe: int
    mae_min: float | None
    rmse_min: float | None
    coverage: float | None


def score(pairs: list[tuple[datetime, EtaEstimate]]) -> Score:
    """pairs = (actual arrival, answer). passed counts as false_passed (the question is always
    before the arrival) and is kept out of MAE; maybe_passed counts as maybe and is not answered either;
    answers without an eta are not answered."""
    errors, inside, false_passed, maybe = [], 0, 0, 0
    for actual, e in pairs:
        if e.status == EtaStatus.passed:
            false_passed += 1
        elif e.status == EtaStatus.maybe_passed:
            maybe += 1
        elif e.eta is not None:
            errors.append((e.eta - actual).total_seconds() / 60)
            inside += e.eta_low <= actual <= e.eta_high
    if not errors:
        return Score(len(pairs), 0, false_passed, maybe, None, None, None)
    n = len(errors)
    return Score(len(pairs), n, false_passed, maybe, sum(map(abs, errors)) / n,
                 math.sqrt(sum(x * x for x in errors) / n), inside / n)


class Answer(NamedTuple):
    stop_id: int
    arrived_at: datetime
    service_date: date


Replies = dict[tuple[str, int], list[EtaEstimate]]  # (config, lead) -> one reply per answer, in answer order
# lead > 0: asked that long before the arrival; lead < 0: asked after it (question time = arrived_at - lead).


@dataclass
class Result:
    questions: int
    per_day: dict[date, int]
    scores: dict[tuple[str, int], Score] = field(default_factory=dict)
    common: dict[tuple[str, int], Score] = field(default_factory=dict)
    statuses: dict[tuple[str, int], Counter] = field(default_factory=dict)
    errors: dict[tuple[str, int], list[float]] = field(default_factory=dict)  # eta - actual (min), common subset
    missed: dict[tuple[str, int], int] = field(default_factory=dict)  # (config, minutes after) -> neither passed nor maybe
    missed_maybe: dict[tuple[str, int], int] = field(default_factory=dict)  # (config, minutes after) -> maybe_passed


def _answered(e: EtaEstimate) -> bool:
    return e.status not in (EtaStatus.passed, EtaStatus.maybe_passed) and e.eta is not None


def load_answers(session: Session, sample: int | None = None, seed: int = 42, start: date = TEST_START,
                 end: date | None = None) -> list[Answer]:
    answers = [Answer(*r) for r in session.execute(ANSWERS_SQL, {"start": start, "end": end})]
    if sample is not None and sample < len(answers):
        answers = random.Random(seed).sample(answers, sample)
    return answers


def ask(session: Session, answers: list[Answer], history_before: date = TEST_START) -> Replies:
    """Ask every question; questions at the same minute share one estimate_many call per config."""
    replies: Replies = {}
    for lead in LEADS_MIN + tuple(-m for m in AFTER_MIN):
        by_minute: dict[datetime, list[int]] = defaultdict(list)
        for i, a in enumerate(answers):
            by_minute[(a.arrived_at - timedelta(minutes=lead)).replace(second=0, microsecond=0)].append(i)
        for name, (use_history, use_live) in CONFIGS.items():
            got: list[EtaEstimate | None] = [None] * len(answers)
            for at, idx in by_minute.items():
                res = estimate_many(session, [answers[i].stop_id for i in idx], at, history_before=history_before,
                                    use_history=use_history, use_live=use_live, redetect_today=True)
                for i in idx:
                    got[i] = res[answers[i].stop_id]
            replies[(name, lead)] = got
    return replies


def summarize(answers: list[Answer], replies: Replies) -> Result:
    result = Result(len(answers), dict(sorted(Counter(a.service_date for a in answers).items())))
    for lead in LEADS_MIN:
        common = [i for i in range(len(answers)) if all(_answered(replies[(n, lead)][i]) for n in CONFIGS)]
        for name in CONFIGS:
            pairs = [(a.arrived_at, e) for a, e in zip(answers, replies[(name, lead)])]
            result.scores[(name, lead)] = score(pairs)
            result.common[(name, lead)] = score([pairs[i] for i in common])
            result.statuses[(name, lead)] = Counter(e.status.value for _, e in pairs)
            result.errors[(name, lead)] = [(pairs[i][1].eta - pairs[i][0]).total_seconds() / 60 for i in common]
    for m in AFTER_MIN:
        for name in CONFIGS:
            result.missed[(name, m)] = sum(e.status not in (EtaStatus.passed, EtaStatus.maybe_passed)
                                           for e in replies[(name, -m)])
            result.missed_maybe[(name, m)] = sum(e.status == EtaStatus.maybe_passed for e in replies[(name, -m)])
    return result


def evaluate(session: Session, sample: int | None = None, seed: int = 42, start: date = TEST_START,
             end: date | None = None) -> Result:
    answers = load_answers(session, sample, seed, start, end)
    return summarize(answers, ask(session, answers, start))


def split_by_day(answers: list[Answer], parts: int) -> list[list[Answer]]:
    """Whole service dates per chunk (largest day first into the lightest chunk), for parallel workers."""
    by_day: dict[date, list[Answer]] = defaultdict(list)
    for a in answers:
        by_day[a.service_date].append(a)
    chunks: list[list[Answer]] = [[] for _ in range(min(parts, len(by_day)))]
    for day in sorted(by_day, key=lambda d: (-len(by_day[d]), d)):
        min(chunks, key=len).extend(by_day[day])
    return chunks


def _ask_chunk(job: tuple[str, list[Answer], date]) -> Replies:
    """One worker process: its own engine and read-only session."""
    from app.db.session import get_engine

    url, answers, history_before = job
    with Session(get_engine(url)) as session:
        replies = ask(session, answers, history_before)
        session.rollback()
    return replies


def evaluate_parallel(url: str, sample: int | None, seed: int, workers: int, start: date = TEST_START,
                      end: date | None = None) -> Result:
    from app.db.session import get_engine

    with Session(get_engine(url)) as session:
        answers = load_answers(session, sample, seed, start, end)
    chunks = split_by_day(answers, workers)
    with ProcessPoolExecutor(len(chunks)) as pool:
        parts = list(pool.map(_ask_chunk, [(url, c, start) for c in chunks]))
    merged: Replies = {key: [e for part in parts for e in part[key]] for key in parts[0]}
    return summarize([a for c in chunks for a in c], merged)


def _fmt(x: float | None, pct: bool = False) -> str:
    if x is None:
        return "—"
    return f"{x * 100:.1f}%" if pct else f"{x:.2f}"


def _pct(n: int, total: int) -> str:
    return f"{n:,}（{_fmt(n / total if total else None, True)}）"


def render(result: Result, command: str) -> str:
    days = list(result.per_day)
    span = f"{days[0].isoformat()} ～ {days[-1].isoformat()}" if days else "無"
    lines = [f"指令：`{command}`", "", f"問題數（答案日期 {span}）：{result.questions:,}", "",
             "## 各方法自己答得出來的", "",
             "| 方法 | 提前 | 問題 | 有答 | MAE（分） | RMSE（分） | 落在範圍內 | 誤判已過 | 可能已過 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for lead in LEADS_MIN:
        for name in CONFIGS:
            s = result.scores[(name, lead)]
            lines.append(f"| {name} | {lead} 分 | {s.asked:,} | {s.answered:,} | {_fmt(s.mae_min)} | "
                         f"{_fmt(s.rmse_min)} | {_fmt(s.coverage, True)} | "
                         f"{_pct(s.false_passed, s.asked)} | {_pct(s.maybe, s.asked)} |")
    lines += ["", "## 三種方法都答得出來的共同部分", "",
              "| 方法 | 提前 | 共同題數 | MAE（分） | RMSE（分） | 落在範圍內 |", "|---|---|---|---|---|---|"]
    for lead in LEADS_MIN:
        for name in CONFIGS:
            s = result.common[(name, lead)]
            lines.append(f"| {name} | {lead} 分 | {s.answered:,} | {_fmt(s.mae_min)} | {_fmt(s.rmse_min)} | "
                         f"{_fmt(s.coverage, True)} |")
    lines += ["", "## 車走了之後（漏報已過）", "", "| 方法 | 到點後 | 問題 | 說沒過 | 說可能已過 |", "|---|---|---|---|---|"]
    for m in AFTER_MIN:
        for name in CONFIGS:
            asked = result.questions
            lines.append(f"| {name} | {m} 分 | {asked:,} | {_pct(result.missed[(name, m)], asked)} | "
                         f"{_pct(result.missed_maybe[(name, m)], asked)} |")
    statuses = [st.value for st in EtaStatus]
    lines += ["", "## 回答的 status 筆數", "", "| 方法 | 提前 | " + " | ".join(statuses) + " |",
              "|---|---|" + "---|" * len(statuses)]
    for lead in LEADS_MIN:
        for name in CONFIGS:
            c = result.statuses[(name, lead)]
            lines.append(f"| {name} | {lead} 分 | " + " | ".join(f"{c.get(st, 0):,}" for st in statuses) + " |")
    lines += ["", "## 測試段每天的問題數", "", "| 日期 | 問題 |", "|---|---|"]
    lines += [f"| {d.isoformat()} | {n:,} |" for d, n in result.per_day.items()]
    return "\n".join(lines) + "\n"


def run_cli(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m app.modules.eta.evaluate")
    p.add_argument("--sample", type=int)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--out")
    p.add_argument("--charts", help="directory for eta-error-cdf.svg and eta-by-lead.svg")
    p.add_argument("--from", dest="start", type=date.fromisoformat, default=TEST_START,
                   help="first answer service date; history is cut here (default 2026-11-07)")
    p.add_argument("--to", dest="end", type=date.fromisoformat, default=None,
                   help="last answer service date, inclusive (default: no upper bound)")
    a = p.parse_args(argv)

    from app.core.config import get_settings
    from app.db.session import get_engine

    url = get_settings().host_database_url
    if not url:
        print("HOST_DATABASE_URL is not set")
        return 1
    started = clock.monotonic()
    if a.workers > 1:
        result = evaluate_parallel(url, a.sample, a.seed, a.workers, a.start, a.end)
    else:
        with Session(get_engine(url)) as session:
            result = evaluate(session, a.sample, a.seed, a.start, a.end)
            session.rollback()
    command = "python -m app.modules.eta.evaluate " + " ".join(argv)
    body = render(result, command.strip())
    print(body)
    print(f"{clock.monotonic() - started:.0f} s")
    if a.out:
        Path(a.out).write_text(body, encoding="utf-8")
    if a.charts:
        out = Path(a.charts)
        out.mkdir(parents=True, exist_ok=True)
        (out / "eta-error-cdf.svg").write_text(error_cdf_svg(result), encoding="utf-8")
        (out / "eta-by-lead.svg").write_text(by_lead_svg(result), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))
