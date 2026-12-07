"""ETA evaluation on the test period (docs/specs/2026-12-07-eta-design.md §4.6).

Answers: arrivals detected on service dates >= 2026-11-07. Each is asked 10, 30 and 60 minutes before
it happened (rounded down to the minute so questions at the same minute share one query), with three
configurations. History is cut at 2026-11-07, so nothing from the test period feeds the baselines.

CLI (HOST_DATABASE_URL, read-only):
    python -m app.modules.eta.evaluate [--sample N] [--seed 42] [--out PATH]
"""
import argparse
import math
import random
import sys
import time as clock
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.schemas import EtaEstimate, EtaStatus
from app.modules.eta.service import estimate_many

TEST_START = date(2026, 11, 7)
LEADS_MIN = (10, 30, 60)
CONFIGS = {"schedule": (False, False), "history": (True, False), "full": (True, True)}  # (history, live)
ANSWERS_SQL = text("SELECT stop_id, arrived_at, service_date FROM stop_arrivals "
                   "WHERE service_date >= :start ORDER BY id")


@dataclass
class Score:
    asked: int
    answered: int
    false_passed: int
    mae_min: float | None
    rmse_min: float | None
    coverage: float | None


def score(pairs: list[tuple[datetime, EtaEstimate]]) -> Score:
    """pairs = (actual arrival, answer). passed counts as false_passed (the question is always
    before the arrival) and is kept out of MAE; answers without an eta are not answered."""
    errors, inside, false_passed = [], 0, 0
    for actual, e in pairs:
        if e.status == EtaStatus.passed:
            false_passed += 1
        elif e.eta is not None:
            errors.append((e.eta - actual).total_seconds() / 60)
            inside += e.eta_low <= actual <= e.eta_high
    if not errors:
        return Score(len(pairs), 0, false_passed, None, None, None)
    n = len(errors)
    return Score(len(pairs), n, false_passed, sum(map(abs, errors)) / n,
                 math.sqrt(sum(x * x for x in errors) / n), inside / n)


@dataclass
class Result:
    questions: int
    per_day: dict[date, int]
    scores: dict[tuple[str, int], Score] = field(default_factory=dict)
    common: dict[tuple[str, int], Score] = field(default_factory=dict)
    statuses: dict[tuple[str, int], Counter] = field(default_factory=dict)


def _answered(e: EtaEstimate) -> bool:
    return e.status != EtaStatus.passed and e.eta is not None


def evaluate(session: Session, sample: int | None = None, seed: int = 42) -> Result:
    answers = session.execute(ANSWERS_SQL, {"start": TEST_START}).all()
    if sample is not None and sample < len(answers):
        answers = random.Random(seed).sample(answers, sample)
    result = Result(len(answers), dict(sorted(Counter(a.service_date for a in answers).items())))

    for lead in LEADS_MIN:
        by_minute: dict[datetime, list] = defaultdict(list)
        for a in answers:
            by_minute[(a.arrived_at - timedelta(minutes=lead)).replace(second=0, microsecond=0)].append(a)
        replies: dict[str, list[tuple[datetime, EtaEstimate]]] = {name: [] for name in CONFIGS}
        for at, group in by_minute.items():
            for name, (use_history, use_live) in CONFIGS.items():
                got = estimate_many(session, [a.stop_id for a in group], at, history_before=TEST_START,
                                    use_history=use_history, use_live=use_live)
                replies[name].extend((a.arrived_at, got[a.stop_id]) for a in group)
        # Same question order in every configuration, so index i is the same question.
        common = [i for i in range(len(answers)) if all(_answered(replies[n][i][1]) for n in CONFIGS)]
        for name, pairs in replies.items():
            result.scores[(name, lead)] = score(pairs)
            result.common[(name, lead)] = score([pairs[i] for i in common])
            result.statuses[(name, lead)] = Counter(e.status.value for _, e in pairs)
    return result


def _fmt(x: float | None, pct: bool = False) -> str:
    if x is None:
        return "—"
    return f"{x * 100:.1f}%" if pct else f"{x:.2f}"


def render(result: Result, command: str) -> str:
    lines = [f"指令：`{command}`", "", f"問題數（測試段到點）：{result.questions:,}", "",
             "## 各方法自己答得出來的", "",
             "| 方法 | 提前 | 問題 | 有答 | MAE（分） | RMSE（分） | 落在範圍內 | 誤判已過 |",
             "|---|---|---|---|---|---|---|---|"]
    for lead in LEADS_MIN:
        for name in CONFIGS:
            s = result.scores[(name, lead)]
            lines.append(f"| {name} | {lead} 分 | {s.asked:,} | {s.answered:,} | {_fmt(s.mae_min)} | "
                         f"{_fmt(s.rmse_min)} | {_fmt(s.coverage, True)} | "
                         f"{s.false_passed:,}（{_fmt(s.false_passed / s.asked if s.asked else None, True)}） |")
    lines += ["", "## 三種方法都答得出來的共同部分", "",
              "| 方法 | 提前 | 共同題數 | MAE（分） | RMSE（分） | 落在範圍內 |", "|---|---|---|---|---|---|"]
    for lead in LEADS_MIN:
        for name in CONFIGS:
            s = result.common[(name, lead)]
            lines.append(f"| {name} | {lead} 分 | {s.answered:,} | {_fmt(s.mae_min)} | {_fmt(s.rmse_min)} | "
                         f"{_fmt(s.coverage, True)} |")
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
    p.add_argument("--out")
    a = p.parse_args(argv)

    from app.core.config import get_settings
    from app.db.session import get_engine

    url = get_settings().host_database_url
    if not url:
        print("HOST_DATABASE_URL is not set")
        return 1
    started = clock.monotonic()
    with Session(get_engine(url)) as session:
        result = evaluate(session, a.sample, a.seed)
        session.rollback()
    command = "python -m app.modules.eta.evaluate " + " ".join(argv)
    body = render(result, command.strip())
    print(body)
    print(f"{clock.monotonic() - started:.0f} s")
    if a.out:
        Path(a.out).write_text(body, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))
