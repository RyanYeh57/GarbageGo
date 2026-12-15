# 推薦趕上率評估 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 離線重播測試段，量 4 種方法（`nearest`、`schedule`、`history`、`full`）推薦的點真的趕得上垃圾車的比例，寫成研究報告。

**Architecture:** `recommend()` 加兩個可選參數（ETA 設定、步行函式），預設值維持現在 API 行為；新的 `backend/app/modules/recommendation/evaluate.py` 出題、呼叫同一個 `recommend()`、用 `stop_arrivals` 判趕上、算指標和以日期重抽的 bootstrap 信賴區間。CLI 比照 `app.modules.eta.evaluate`。

**Tech Stack:** Python 3.12、SQLAlchemy 2.0、PostgreSQL/PostGIS、pytest。不新增套件。

**Spec:** `docs/specs/2026-12-15-recommendation-catch-rate-design.md`

## Global Constraints

- 分支：`feat/recommendation-catch-rate`（從 `main` 開）。
- 不新增依賴（`statistics`、`random`、`math` 用標準庫）。
- `POST /recommendations` 對外行為、回應格式不變；`tests/recommendation/test_service.py` 原有測試全部照過。
- 設定值不動：安全緩衝 `recommend_buffer_s = 180`、半徑 500 m、`recommend_max_walk_targets = 10`。
- 步行一律直線 × 1.3 ÷ 1.2 m/s（`gis` 現有 `DETOUR_FACTOR`、`WALK_SPEED_MPS`）。
- 出題：位置離錨點 100～400 m、方向 0～360°；`at` = 錨點表定開始 − 0～60 分（整分鐘）；時間一律臺北時區（`app.core.clock.TAIPEI`）。
- 趕上：當天該點任一 `arrived_at ≥ at + 步行秒數`；沒紀錄 = `unknown`。
- Bootstrap：以日期為單位重抽 1,000 次，seed 42，95% 區間。
- 開發段 `--from 2026-10-24 --to 2026-11-06` 只檢查程式；測試段 `--from 2026-11-07 --to 2026-11-19` **只跑一次**，跑完不改任何參數。
- 報告、Log 不印假使用者座標。
- `recommendation/service.py` 不寫 SQL；`evaluate.py` 是離線工具，可放唯讀 SQL（比照 `eta/evaluate.py`）。
- 不要 stage 開工前就存在的未提交變更：`DESIGN.md`、`docs/research/opendata-api-check.md`、`docs/proposal/*`、`期末專題.md`。
- Commit message 英文、Conventional Commits，結尾加 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。
- 跑測試：虛擬環境內 `cd backend`；DB 測試需要 Docker Desktop 開著。

## Review Focus

1. **表定開始在 01:00 以前的點**：`at` 往前推 60 分會跨到前一天，`day_indexes` 會查錯星期。預期：這種錨點不出題（Task 3 測試 `test_load_anchors_skips_slots_before_1am`）。
2. **重抽到的日期組合裡，某方法沒有任何「有答案」的主推薦**：預期該次重抽跳過，不當成 0；全部跳過回 `None`（Task 4 測試 `test_bootstrap_skips_empty_resamples`）。
3. **某方法整段都沒給推薦**：比例回 `None`，報告印「—」，不能除以 0 當掉（Task 4 測試 `test_summarize_no_answers_gives_none_rates`）。
4. **主推薦趕上，但「半徑內有點趕得上」卻是 False**：不應該發生（主推薦一定在 500 m 內、步行算法相同）。預期：`caught ⇒ catchable`（Task 3 測試 `test_ask_one_caught_implies_catchable`）。
5. **`stop_arrivals` 有事後回補、但問題當下 GPS 還看不到的到點**：評估不可以讀回補表判「已過」。預期：回補說 18:20 到過、但沒有 GPS 點時，`full` 仍給推薦（Task 3 測試 `test_ask_one_redetects_instead_of_reading_backfill`）。

---

### Task 1: `recommend()` 可注入 ETA 設定和步行函式

**Files:**
- Modify: `backend/app/modules/gis/service.py`（`find_nearby_stops` 加 `limit`；新增 `straight_walk`）
- Modify: `backend/app/modules/recommendation/service.py`（新增 `EtaOptions`、`recommend` 加參數）
- Test: `backend/tests/recommendation/test_service.py`、`backend/tests/gis/test_nearby.py`

**Interfaces:**
- Produces:
  - `gis.service.find_nearby_stops(session, lat, lon, radius_m, at, limit: int | None = MAX_NEARBY) -> list[StopCandidate]`：`limit=None` 不設上限（SQL `LIMIT NULL`）。
  - `gis.service.straight_walk(origin: tuple[float, float], targets: dict[int, tuple[float, float]]) -> dict[int, WalkEstimate]`：每點用 `_fallback_walk`，`method="fallback"`，不呼叫 Valhalla。`walk_times` 的直線部分改用它的單點邏輯（不要重複公式）。
  - `recommendation.service.EtaOptions`：`@dataclass(frozen=True)`，欄位 `history_before: date | None = None`、`use_history: bool = True`、`use_live: bool = True`、`redetect_today: bool = False`，原樣傳給 `eta_service.estimate_many`。
  - `recommendation.service.recommend(session, lat, lon, at, deadline=None, radius_m=500, eta_options: EtaOptions = EtaOptions(), walk_fn: WalkFn | None = None) -> RecommendationResponse`；`walk_fn=None` 時用 `gis.walk_times`（呼叫時才取，讓既有 monkeypatch 照常生效）。`WalkFn = Callable[[tuple[float, float], dict[int, tuple[float, float]]], dict[int, WalkEstimate]]`。

- [ ] **Step 1: 開分支、先 commit 設計文件**

```bash
git switch -c feat/recommendation-catch-rate
git add docs/specs/2026-12-15-recommendation-catch-rate-design.md docs/plans/2026-12-15-recommendation-catch-rate.md docs/plans/2026-12-15-final-deliverables-todo.md
git commit -m "docs: add catch-rate evaluation design, plan and final deliverables todo"
```

- [ ] **Step 2: 寫失敗的測試**

`tests/recommendation/test_service.py` 新增（沿用檔案內 `at()`、`run()`、`matrix_calls`）：

```python
NOV9 = date(2026, 11, 9)  # Monday, day_index 1

def test_recommend_walk_fn_skips_valhalla(db_session, add_stop, matrix_calls):
    add_stop(1, slots=EVENING)
    r = run(db_session, at(18, 0), walk_fn=gis.straight_walk)
    assert matrix_calls == []
    assert r.primary.walk.method == "fallback"

def test_recommend_eta_options_switch_history_off(db_session, add_stop, add_arrival, matrix_calls):
    sid = add_stop(1, slots=EVENING)
    for d in (date(2026, 10, 19), date(2026, 10, 26), date(2026, 11, 2)):
        add_arrival(sid, d, datetime.combine(d, time(19, 10), TAIPEI))
    assert run(db_session, at(18, 0, NOV9)).primary.eta.status == EtaStatus.historical
    off = run(db_session, at(18, 0, NOV9), eta_options=EtaOptions(use_history=False, use_live=False))
    assert off.primary.eta.status == EtaStatus.schedule_only
```

`tests/gis/test_nearby.py` 新增：

```python
def test_find_nearby_stops_limit_none_returns_all(db_session, add_stop):
    for n in range(1, 53):
        add_stop(n, dlat=0.00005 * n, slots=[(1, "general", time(19, 0), time(19, 0))])
    when = datetime(2026, 10, 5, 18, 0, tzinfo=TAIPEI)
    assert len(find_nearby_stops(db_session, *USER, 500, when)) == 50
    assert len(find_nearby_stops(db_session, *USER, 500, when, limit=None)) == 52
```

- [ ] **Step 3: 跑測試確認失敗**

Run: `pytest tests/recommendation/test_service.py tests/gis/test_nearby.py -q`
Expected: FAIL（`straight_walk`、`EtaOptions`、`limit` 不存在）

- [ ] **Step 4: 實作上面 Interfaces 列的 4 項**

- [ ] **Step 5: 跑全部後端測試**

Run: `pytest -q`
Expected: 全部 PASS（原有 284 個 + 新增 3 個）

- [ ] **Step 6: Commit**

```bash
git add backend/app/modules/gis/service.py backend/app/modules/recommendation/service.py backend/tests/recommendation/test_service.py backend/tests/gis/test_nearby.py
git commit -m "refactor(recommendation): allow injecting ETA options and walk function"
```

---

### Task 2: 出題與判趕上（純函式）

**Files:**
- Create: `backend/app/modules/recommendation/evaluate.py`
- Test: `backend/tests/recommendation/test_evaluate.py`

**Interfaces:**
- Consumes: `gis.service._straight_m`（測試用來量距離）、`StopCandidate`、`ScheduleSlot`、`WasteKind`
- Produces（都在 `evaluate.py`）：
  - `Outcome = Literal["caught", "missed", "unknown"]`
  - `class Anchor(NamedTuple)`：`stop_id: int`、`lat: float`、`lon: float`、`service_date: date`、`start: datetime`
  - `class Question(NamedTuple)`：`service_date: date`、`lat: float`、`lon: float`、`at: datetime`
  - `offset_point(lat: float, lon: float, distance_m: float, bearing_deg: float) -> tuple[float, float]`：球面目的點公式，地球半徑用 `gis.service.EARTH_RADIUS_M`
  - `make_questions(anchors: list[Anchor], n: int, seed: int) -> list[Question]`：`random.Random(seed)`，每題依序抽：錨點（可重複）、距離 `uniform(100, 400)`、方向 `uniform(0, 360)`、分鐘 `randint(0, 60)`；`at = anchor.start - timedelta(minutes=m)`
  - `judge(arrivals: list[datetime], user_at: datetime) -> tuple[Outcome, float | None]`：空 → `("unknown", None)`；有 `≥ user_at` → `("caught", 最早那筆與 user_at 差幾分)`；否則 `("missed", None)`
  - `nearest_pick(stops: list[StopCandidate], at: datetime) -> StopCandidate | None`：`stops` 已由近到遠；第一個「今天有 `general` 時段、而且 `at` ≤ 該時段結束（`at` 的日期 + `end`，臺北時區）」的點

- [ ] **Step 1: 寫失敗的測試**

```python
def test_offset_point_distance():
    lat, lon = offset_point(24.1477, 120.6736, 250, 37)
    assert _straight_m(24.1477, 120.6736, lat, lon) == pytest.approx(250, abs=0.5)

def test_make_questions_fixed_seed_and_ranges():
    a = Anchor(1, 24.1477, 120.6736, date(2026, 11, 9), datetime(2026, 11, 9, 19, 0, tzinfo=TAIPEI))
    qs = make_questions([a], 200, seed=42)
    assert qs == make_questions([a], 200, seed=42)
    for q in qs:
        assert 100 - 0.5 <= _straight_m(a.lat, a.lon, q.lat, q.lon) <= 400 + 0.5
        assert a.start - timedelta(minutes=60) <= q.at <= a.start
        assert q.at.second == 0 and q.at.tzinfo is not None and q.service_date == a.service_date

def test_judge_equal_time_is_caught():
    assert judge([T(19, 5)], T(19, 5)) == ("caught", 0.0)

def test_judge_one_second_late_is_missed():
    assert judge([T(19, 5)], T(19, 5) + timedelta(seconds=1)) == ("missed", None)

def test_judge_no_record_is_unknown():
    assert judge([], T(19, 5)) == ("unknown", None)

def test_judge_any_later_record_is_caught():
    assert judge([T(18, 0), T(19, 30)], T(19, 0)) == ("caught", 30.0)

def test_nearest_pick_skips_ended_and_non_general():
    ended = candidate(1, [("general", time(18, 0), time(18, 0))])
    recycle = candidate(2, [("recycle", time(19, 0), time(19, 0))])
    ok = candidate(3, [("general", time(19, 0), time(19, 0))])
    assert nearest_pick([ended, recycle, ok], T(18, 30)).id == 3
    assert nearest_pick([ended], T(18, 30)) is None
```

（`T(h, m)` = 2026-11-09 臺北時間；`candidate(id, slots)` 是測試檔裡建 `StopCandidate` 的小 helper，欄位照 `app.api.schemas`。若 `WasteKind` 沒有 `recycle`，改用它實際有的非 `general` 值。）

- [ ] **Step 2: 跑測試確認失敗**

Run: `pytest tests/recommendation/test_evaluate.py -q`
Expected: FAIL（module 不存在）

- [ ] **Step 3: 實作 Interfaces 列的型別和 4 個函式**

- [ ] **Step 4: 跑測試確認通過**

Run: `pytest tests/recommendation/test_evaluate.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/modules/recommendation/evaluate.py backend/tests/recommendation/test_evaluate.py
git commit -m "feat(recommendation): question generation and catch judgment for evaluation"
```

---

### Task 3: 讀資料、對一題跑 4 種方法

**Files:**
- Modify: `backend/app/modules/recommendation/evaluate.py`
- Test: `backend/tests/recommendation/test_evaluate.py`

**Interfaces:**
- Consumes: Task 1 的 `recommend(..., eta_options, walk_fn)`、`EtaOptions`、`find_nearby_stops(..., limit=None)`、`straight_walk`；Task 2 的全部；`app.modules.eta.arrivals.day_indexes(day)`；`app.modules.eta.evaluate.load_answers(session, start=, end=)`；`gis.service.VISIBLE`
- Produces：
  - `MIN_DAY_ARRIVALS = 1000`（到點數少於這個的日期不出題，排除只有幾筆的星期三和只到早上的 11-19）
  - `METHODS = ("nearest", "schedule", "history", "full")`
  - `ETA_CONFIGS = {"schedule": (False, False), "history": (True, False), "full": (True, True)}`（`use_history`, `use_live`）
  - `load_anchors(session, start: date, end: date | None) -> list[Anchor]`：日期 = 範圍內 `stop_arrivals` 筆數 ≥ `MIN_DAY_ARRIVALS` 的 `service_date`；每天取可見（`VISIBLE`）、當天 `day_indexes` 有 `general` 時段、而且 `start_time >= 01:00` 的點，`start` = 日期 + `start_time`（臺北）
  - `load_truth(session, start: date, end: date | None) -> dict[tuple[int, date], list[datetime]]`：用 `load_answers` 分組
  - `@dataclass(frozen=True) class Pick`：`outcome: Outcome | None`（`None` = 沒給主推薦）、`status: str | None`（主推薦的 ETA status；`nearest` 為 `None`）、`walk_s: int | None`、`wait_min: float | None`、`backup_caught: bool`
  - `@dataclass(frozen=True) class QuestionResult`：`service_date: date`、`catchable: bool`、`picks: dict[str, Pick]`
  - `ask_one(session, q: Question, truth, history_before: date) -> QuestionResult`：
    - `catchable`：`find_nearby_stops(..., 500, q.at, limit=None)` 裡今天有 `general` 時段的點，任一點 `judge(truth[(id, day)], q.at + 直線步行)` 為 `caught`
    - `nearest`：`find_nearby_stops(..., 500, q.at)`（上限 50，跟 App 一樣）→ `nearest_pick` → 直線步行 → `judge`；沒有備案
    - 其餘 3 種：`recommend(session, q.lat, q.lon, q.at, eta_options=EtaOptions(history_before, use_history, use_live, redetect_today=True), walk_fn=straight_walk)`；主推薦 `judge`，`backup_caught` = 任一備案 `judge` 為 `caught`
  - `ask(session, questions, truth, history_before) -> list[QuestionResult]`

- [ ] **Step 1: 寫失敗的測試（DB）**

測試檔共用常數：`NOV9 = date(2026, 11, 9)`（星期一）、`EVENING_MON = [(1, "general", time(19, 0), time(19, 0))]`（點在 USER 北方約 111 m，直線步行約 120 秒）、`Q = Question(NOV9, *USER, T(18, 30))`、`HISTORY_BEFORE = date(2026, 11, 7)`。模組名和函式同名，測試用 `from app.modules.recommendation import evaluate`。

```python
def test_ask_one_caught(db_session, add_stop, add_arrival):
    sid = add_stop(1, slots=EVENING_MON)
    add_arrival(sid, NOV9, T(19, 5))
    r = ask_one(db_session, Q, load_truth(db_session, NOV9, NOV9), HISTORY_BEFORE)
    assert r.catchable
    for m in METHODS:
        assert r.picks[m].outcome == "caught"
    assert r.picks["full"].wait_min == pytest.approx(33, abs=1)

def test_ask_one_missed(db_session, add_stop, add_arrival):
    sid = add_stop(1, slots=EVENING_MON)
    add_arrival(sid, NOV9, T(18, 31), evidence_at=T(18, 31))
    r = ask_one(db_session, Q, load_truth(db_session, NOV9, NOV9), HISTORY_BEFORE)
    assert not r.catchable
    assert r.picks["full"].outcome == "missed"

def test_ask_one_unknown_without_record(db_session, add_stop):
    add_stop(1, slots=EVENING_MON)
    r = ask_one(db_session, Q, {}, HISTORY_BEFORE)
    assert r.picks["full"].outcome == "unknown"

def test_ask_one_redetects_instead_of_reading_backfill(db_session, add_stop, add_arrival):
    sid = add_stop(1, slots=EVENING_MON)
    add_arrival(sid, NOV9, T(18, 20), evidence_at=T(18, 20))  # backfill only, no GPS pings
    r = ask_one(db_session, Q, load_truth(db_session, NOV9, NOV9), HISTORY_BEFORE)
    assert r.picks["full"].outcome == "missed"  # a primary was given: backfill not read as passed

def test_ask_one_caught_implies_catchable(db_session, add_stop, add_arrival):
    for n, minute in ((1, 5), (2, 40), (3, 25)):
        sid = add_stop(n, dlat=0.001 * n, slots=EVENING_MON)
        add_arrival(sid, NOV9, T(19, minute))
    r = ask_one(db_session, Q, load_truth(db_session, NOV9, NOV9), HISTORY_BEFORE)
    assert all(p.outcome != "caught" or r.catchable for p in r.picks.values())

def test_load_anchors_skips_slots_before_1am(db_session, add_stop, add_arrival, monkeypatch):
    monkeypatch.setattr(evaluate, "MIN_DAY_ARRIVALS", 1)
    early = add_stop(1, slots=[(1, "general", time(0, 30), time(0, 30))])
    late = add_stop(2, dlat=0.002, slots=EVENING_MON)
    add_arrival(late, NOV9, T(19, 5))
    ids = {a.stop_id for a in load_anchors(db_session, NOV9, NOV9)}
    assert late in ids and early not in ids
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `pytest tests/recommendation/test_evaluate.py -q`
Expected: FAIL（`ask_one` 等不存在）

- [ ] **Step 3: 實作 Interfaces 列的常數、型別和函式**

- [ ] **Step 4: 跑測試確認通過**

Run: `pytest tests/recommendation -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/modules/recommendation/evaluate.py backend/tests/recommendation/test_evaluate.py
git commit -m "feat(recommendation): replay one question across four methods"
```

---

### Task 4: 指標與信賴區間

**Files:**
- Modify: `backend/app/modules/recommendation/evaluate.py`
- Test: `backend/tests/recommendation/test_evaluate.py`

**Interfaces:**
- Consumes: Task 3 的 `QuestionResult`、`Pick`、`METHODS`
- Produces：
  - `@dataclass class MethodScore`：計數 `questions`、`answered`（有主推薦）、`known`（主推薦不是 `unknown`）、`caught`、`unknown`、`missed`、`backup_rescued`（`missed` 裡 `backup_caught`）、`no_answer`、`no_answer_catchable`、`catchable`（全部題目裡 `catchable` 的題數）；`wait_median`、`wait_p90`（分，caught 的 `wait_min`）、`walk_median_min`；`by_status: dict[str, tuple[int, int]]`（status → (caught, known)）
  - 比例 property（分母 0 回 `None`）：`answer_rate = answered/questions`、`catch_rate = caught/known`、`backup_rate = backup_rescued/missed`、`missed_opportunity_rate = no_answer_catchable/no_answer`、`ceiling_rate = catchable/questions`
  - `summarize(results: list[QuestionResult]) -> dict[str, MethodScore]`
  - `bootstrap_ci(results: list[QuestionResult], stat: Callable[[list[QuestionResult]], float | None], n: int = 1000, seed: int = 42) -> tuple[float, float] | None`：依 `service_date` 分組，每次有放回地抽同樣天數，接起來算 `stat`；`None` 的那次跳過；全部跳過回 `None`；區間 = `statistics.quantiles(vals, n=40, method="inclusive")` 的第一個和最後一個切點
  - `CI_STATS: dict[str, Callable]`：`"{m}.answer_rate"`、`"{m}.catch_rate"`（每個方法）、`"full-nearest.catch_rate"`（兩者都不是 `None` 才算差）

- [ ] **Step 1: 寫失敗的測試**

用 helper `qr(day, catchable, **picks)` 直接造 `QuestionResult`。

```python
def test_summarize_rates():
    rs = [qr(D1, True, full=pick("caught", wait=4)), qr(D1, True, full=pick("missed", backup=True)),
          qr(D2, True, full=pick("unknown")), qr(D2, True, full=pick(None)), qr(D2, False, full=pick(None))]
    s = summarize(rs)["full"]
    assert (s.questions, s.answered, s.known, s.caught) == (5, 3, 2, 1)
    assert s.answer_rate == pytest.approx(3 / 5) and s.catch_rate == pytest.approx(1 / 2)
    assert s.backup_rate == pytest.approx(1.0)
    assert s.missed_opportunity_rate == pytest.approx(1 / 2)
    assert s.ceiling_rate == pytest.approx(4 / 5)

def test_summarize_no_answers_gives_none_rates():
    s = summarize([qr(D1, False, full=pick(None))])["full"]
    assert s.catch_rate is None and s.backup_rate is None and s.wait_median is None

def test_bootstrap_fixed_seed_and_single_day_is_point():
    rs = [qr(D1, True, full=pick("caught")), qr(D1, True, full=pick("missed"))]
    stat = CI_STATS["full.catch_rate"]
    assert bootstrap_ci(rs, stat) == bootstrap_ci(rs, stat) == (pytest.approx(0.5), pytest.approx(0.5))

def test_bootstrap_skips_empty_resamples():
    rs = [qr(D1, True, full=pick("caught")), qr(D2, False, full=pick(None))]
    low, high = bootstrap_ci(rs, CI_STATS["full.catch_rate"])
    assert low == pytest.approx(1.0) and high == pytest.approx(1.0)
    assert bootstrap_ci([qr(D1, False, full=pick(None))], CI_STATS["full.catch_rate"]) is None

def test_full_minus_nearest_direction():
    rs = [qr(D1, True, full=pick("caught"), nearest=pick("missed")),
          qr(D2, True, full=pick("caught"), nearest=pick("missed"))]
    assert bootstrap_ci(rs, CI_STATS["full-nearest.catch_rate"]) == (pytest.approx(1.0), pytest.approx(1.0))
```

（`pick(outcome, wait=None, backup=False, status="live", walk_s=120)`；`qr` 沒給的方法補 `pick(None)`。）

- [ ] **Step 2: 跑測試確認失敗**

Run: `pytest tests/recommendation/test_evaluate.py -q`
Expected: FAIL

- [ ] **Step 3: 實作 `MethodScore`、`summarize`、`bootstrap_ci`、`CI_STATS`**

- [ ] **Step 4: 跑測試確認通過**

Run: `pytest tests/recommendation -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/modules/recommendation/evaluate.py backend/tests/recommendation/test_evaluate.py
git commit -m "feat(recommendation): catch-rate metrics with day-level bootstrap intervals"
```

---

### Task 5: 報告輸出與 CLI

**Files:**
- Modify: `backend/app/modules/recommendation/evaluate.py`
- Test: `backend/tests/recommendation/test_evaluate.py`

**Interfaces:**
- Consumes: Task 2～4 全部；`app.modules.eta.evaluate.split_by_day`（它只用 `.service_date`，直接拿來分 `Question`）
- Produces：
  - `@dataclass class Report`：`questions: int`、`per_day: dict[date, int]`、`scores: dict[str, MethodScore]`、`cis: dict[str, tuple[float, float] | None]`
  - `evaluate(session, sample: int = 5000, seed: int = 42, start: date = TEST_START, end: date | None = None) -> Report`：`load_anchors` → `make_questions` → `load_truth` → `ask(..., history_before=start)` → `summarize` → 每個 `CI_STATS` 跑 `bootstrap_ci`
  - `evaluate_parallel(url, sample, seed, workers, start, end) -> Report`：主程序出題；`split_by_day` 分給 `ProcessPoolExecutor`；每個 worker 自己開唯讀 session、自己 `load_truth`
  - `render(report: Report, command: str) -> str`：Markdown，區塊依序：指令、題數與日期、各方法主表（回答率〔區間〕、趕上率〔區間〕、誤判率、不知道、備案救回率、錯失率、等多久中位數/P90、走多久中位數）、理想上限、`full − nearest` 趕上率差〔區間〕、`full` 依 status 分開的趕上率、每天題數。`None` 印「—」。**不印任何座標。**
  - `run_cli(argv: list[str]) -> int`：參數 `--sample`（預設 5000）、`--seed`（42）、`--workers`（1）、`--out`、`--from`（預設 `TEST_START = date(2026, 11, 7)`）、`--to`；用 `get_settings().host_database_url`，沒設回 1；印報告和秒數

- [ ] **Step 1: 寫失敗的測試**

```python
def test_evaluate_end_to_end(db_session, add_stop, add_arrival, monkeypatch):
    monkeypatch.setattr(evaluate, "MIN_DAY_ARRIVALS", 1)
    sid = add_stop(1, slots=EVENING_MON)
    add_arrival(sid, NOV9, T(19, 5))
    rep = evaluate.evaluate(db_session, sample=20, start=NOV9, end=NOV9)
    assert rep.questions == 20 and rep.per_day == {NOV9: 20}
    assert set(rep.scores) == set(METHODS)
    body = render(rep, "python -m app.modules.recommendation.evaluate")
    assert "| full |" in body and "| nearest |" in body
    assert "24.1" not in body  # no coordinates

def test_run_cli_without_url_returns_1(monkeypatch):
    monkeypatch.setattr(get_settings(), "host_database_url", "")
    assert run_cli([]) == 1
```

（若 `Settings` 是 frozen，第 2 個測試改用 `monkeypatch.setenv` + `get_settings.cache_clear()`，照 `tests/core/test_config.py` 的做法。）

- [ ] **Step 2: 跑測試確認失敗**

Run: `pytest tests/recommendation/test_evaluate.py -q`
Expected: FAIL

- [ ] **Step 3: 實作 `Report`、`evaluate`、`evaluate_parallel`、`render`、`run_cli`，檔尾 `if __name__ == "__main__": sys.exit(run_cli(sys.argv[1:]))`；module docstring 寫用法（比照 `eta/evaluate.py`）**

- [ ] **Step 4: 跑全部後端測試**

Run: `pytest -q`
Expected: 全部 PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/modules/recommendation/evaluate.py backend/tests/recommendation/test_evaluate.py
git commit -m "feat(recommendation): catch-rate evaluation report and CLI"
```

---

### Task 6: 實跑、寫報告、同步文件

**Files:**
- Create: `docs/research/recommendation-evaluation.md`
- Modify: `docs/specs/2026-12-08-recommendation-design.md`（§9 加連結）、`docs/plans/2026-12-15-final-deliverables-todo.md`（勾 2-2）、`DESIGN.md`（實作狀態 Evaluation 列、Recommendation Engine 列的「趕上率未評估」）

- [ ] **Step 1: 開發段跑一次（只檢查程式）**

Docker Desktop 開著、本機 DB 起來，`cd backend`：

Run: `python -m app.modules.recommendation.evaluate --from 2026-10-24 --to 2026-11-06 --workers 8`
Expected: 不報錯；題數 5,000；每個方法 `caught ≤ catchable`；`nearest` 回答率 > 90%；記下秒數。數字異常 → 停下，用 superpowers:systematic-debugging 查**程式**錯，不准改參數。

- [ ] **Step 2: 測試段跑一次（正式，只跑這一次）**

Run: `python -m app.modules.recommendation.evaluate --from 2026-11-07 --to 2026-11-19 --workers 8 --out <scratch>/rec-eval-test.md`
Expected: 不報錯；輸出檔存在。跑完**不再重跑、不調參數**。

- [ ] **Step 3: 寫 `docs/research/recommendation-evaluation.md`**

結構比照 `docs/research/eta-evaluation.md`：日期、§1 怎麼評（照 spec §4～§7）、§2 結論（趕上率和回答率一起講；區間跨 0 的差距寫「看不出差別」）、§3 測試段完整表格（貼 Step 2 輸出，含指令）、§4 開發段（只列題數與秒數，說明只用來抓程式錯）、§5 限制（照 spec §10）。**不寫沒跑出來的數字。**

- [ ] **Step 4: 同步文件**

- `docs/specs/2026-12-08-recommendation-design.md` §9 加一行：趕上率見 `docs/research/recommendation-evaluation.md`。
- `docs/plans/2026-12-15-final-deliverables-todo.md` 2-2 打勾。
- `DESIGN.md`：Evaluation 列加推薦趕上率（Verified，日期、題數、出處）；Recommendation Engine 列把「趕上率未評估」改成連結。**`DESIGN.md` 開工前就有使用者未提交的變更：commit 前先問使用者怎麼處理，不要自己 stage。**

- [ ] **Step 5: Commit（不含 `DESIGN.md`，等使用者回覆）**

```bash
git add docs/research/recommendation-evaluation.md docs/specs/2026-12-08-recommendation-design.md docs/plans/2026-12-15-final-deliverables-todo.md
git commit -m "docs(research): recommendation catch-rate evaluation on the test period"
```
