# ETA「可能已過」 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 證據不夠時，ETA 回 `maybe_passed`，不要硬說 `passed`。適用兩種情況：常繞回來的點車提早經過；沒看到車，但時間已過 `eta_high`。

**Architecture:**
- 回補時在 `stop_arrivals` 多記一欄 `early_pass_at`。
- `baseline.py` 用它算出「常繞回來的點」。
- `estimate_many` 依 spec §5.2 決定回 `passed` 還是 `maybe_passed`。
- 評分多算「可能已過」，並能只跑開發段的後 2 週。

**Tech Stack:** Python 3、FastAPI、SQLAlchemy 2、PostGIS、Alembic、pytest。

**Spec:** `docs/specs/2026-12-08-eta-maybe-passed-design.md`

## Global Constraints

- 分支 `feat/eta-maybe-passed`，接在 `fix/eta-passed-window`（PR #21）後面。不要 push，不要開 PR，除非使用者要求。
- 參數只能用開發段（`service_date` < 2026-11-07）決定。測試段評分只跑一次，跑完不再調參數。
- 設定值寫在 `config.py`，不寫死：`habit_gap_min = 10`、`habit_min_records = 4`、`habit_rate_min = 0.25`、`habit_hold_min = 10`。
- `EtaStatus` 的值依序是 `live, historical, schedule_only, stale, passed, maybe_passed, no_data`。
- `EtaEstimate` 新增欄位 `seen_at: TaipeiDatetime | None = None`。
- 不要 commit 別人還沒 commit 的改動：
  - `DESIGN.md` 的 d1–d7 那列
  - `docs/research/opendata-api-check.md`
  - `docs/proposal/*`
  - `期末專題.md`
- `DESIGN.md` 只 stage 自己改的部分，步驟如下：
  1. `git show HEAD:DESIGN.md` 存成暫存檔。
  2. 把同一個修改套到暫存檔和工作檔（注意 CRLF）。
  3. `git hash-object -w <暫存檔>` 取得 blob。
  4. `git update-index --cacheinfo 100644,<blob>,DESIGN.md`。
- Commit 訊息用英文 Conventional Commits，結尾加 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。
- 跑測試：在 `backend/` 下用 Bash 跑 `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`。開始前是 220 passed。
- Docker Desktop 不會自己啟動。測試卡住時先確認 `garbagego-db-1` 是 healthy。
- 跑 CLI 要加 `PYTHONIOENCODING=utf-8`，會用 `.env` 的 `HOST_DATABASE_URL`。只能讀 `.env` 的變數名稱，不能讀值。
- 不要在 log 裡記不必要的精確位置。

## Review Focus

1. **歷史截止日漏資料**：評分時習慣只能用 `history_before` 以前的紀錄。漏掉的話，測試段會偷看自己的答案。→ Task 3 的 `test_habit_window_uses_before`、Task 4 的 `test_habit_respects_history_before`。
2. **上線路和評分路都要生效**：上線讀 `stop_arrivals`（`TODAY_SQL`），評分用 GPS 重算（`redetect_today`）。→ Task 4 兩條路各一個測試。
3. **時段有長度**（例如 19:00–19:30）：提早的判斷看表定開始，最晚的判斷看表定結束 +45。→ Task 4 的 `test_maybe_window_uses_slot_end`。
4. **一次問很多點**：常繞回來和一般的點混在一起，各自判斷。→ Task 4 的 `test_habit_is_per_stop_in_one_call`。
5. **邊界剛好等於**：`at` = 表定結束 +45 還是 `maybe_passed`，+46 才是 `passed`；`evidence_at` = 到點 −10 分也算提早經過。→ Task 2、Task 4 的邊界測試。

---

### Task 1: 新的 status 和評分指標

**Files:**
- Modify: `backend/app/api/schemas.py`（`EtaStatus`、`EtaEstimate`）
- Modify: `backend/app/modules/eta/evaluate.py`
- Test: `backend/tests/api/test_contract.py`、`backend/tests/eta/test_evaluate.py`

**Interfaces:**
- Produces:
  - `EtaStatus.maybe_passed`
  - `EtaEstimate.seen_at`
  - `Score(asked, answered, false_passed, maybe, mae_min, rmse_min, coverage)`：`maybe` 是新的第 4 個欄位。
  - `Result.missed_maybe: dict[tuple[str, int], int]`
  - `load_answers(session, sample=None, seed=42, start: date = TEST_START, end: date | None = None)`
  - `ask(session, answers, history_before: date = TEST_START)`
  - `evaluate(session, sample=None, seed=42, start=TEST_START, end=None)`
  - `evaluate_parallel(url, sample, seed, workers, start=TEST_START, end=None)`
  - CLI 參數 `--from` / `--to`（ISO 日期）

- [ ] **Step 1: 寫失敗的測試**

  - `test_contract.py`：
    - 兩處 enum 斷言改成含 `"maybe_passed"`，順序依 Global Constraints。
    - 欄位集合斷言加 `"seen_at"`。
  - `test_evaluate.py`：
    - `test_score_counts_maybe_separately`：
      ```python
      s = score([(T(19, 0), EtaEstimate(status=EtaStatus.maybe_passed, eta=T(19, 0), eta_low=T(18, 50), eta_high=T(19, 10)))])
      assert (s.asked, s.answered, s.false_passed, s.maybe) == (1, 0, 0, 1)
      ```
      有 `eta` 也不算有答。
    - 原本的 `test_score_*` 加斷言 `s.maybe == 0`。
    - `test_evaluate_date_range`：
      - 一個點，時段 `(1, "general", 19:00, 19:00)`。
      - 答案兩筆：`2026-10-26 19:05`（開發段）和 `2026-11-09 19:05`。
      - 歷史三筆：`10-05`、`10-12`、`10-19` 的 19:00。
      - 呼叫 `evaluate(db_session, start=date(2026, 10, 24), end=date(2026, 11, 6))`。
      - 斷言 `result.per_day == {date(2026, 10, 26): 1}`。
      - 斷言 `result.statuses[("history", 30)] == {"historical": 1}`（三筆歷史都在 10/24 以前）。
    - `test_evaluate_counts_missed_after_arrival`：只改註解和斷言。
      - 問 +30 分時 `at` 是 19:24，在 `eta_high` 之後、19:45 以前，所以回 `maybe_passed`。
      - 斷言 `result.missed[("schedule", 30)] == 0`。
      - 斷言 `result.missed_maybe[("schedule", 30)] == 0`。
      - **說明：** 這一步服務還沒改，所以 `maybe` 是 0。Task 4 會把這兩個值改成 0 和 1。

- [ ] **Step 2: 跑測試，確認失敗**

  Run: `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q tests/api/test_contract.py tests/eta/test_evaluate.py`
  Expected: FAIL（`maybe_passed` / `maybe` / `start` 不存在）。

- [ ] **Step 3: 實作**

  - `schemas.py`：
    - `EtaStatus` 在 `passed` 後面加 `maybe_passed = "maybe_passed"`，註解：`# docs/specs/2026-12-08-eta-maybe-passed-design.md §5`。
    - `EtaEstimate` 在 `method` 後面加 `seen_at`。
  - `evaluate.py`：
    - `score()`：`maybe_passed` 算進 `maybe`，不算進 `false_passed`，也不算有答。
    - `_answered()`：排除 `passed` 和 `maybe_passed`。
    - `summarize()`：
      - `missed` 改成只算「不是 `passed` 也不是 `maybe_passed`」。
      - 新增 `missed_maybe`，算 `maybe_passed` 的數量。
    - `ANSWERS_SQL` 加 `AND (CAST(:end AS date) IS NULL OR service_date <= :end)`。
    - `ask()` 的 `history_before` 參數取代寫死的 `TEST_START`。
    - `_ask_chunk` 的 job 改成 `(url, answers, history_before)`。
    - `render()`：
      - 第一張表加一欄「可能已過」，格式和「誤判已過」一樣。
      - 漏報表改成兩欄：「說沒過」、「說可能已過」。
      - 標題保留「漏報已過」。
      - 開頭的「問題數（測試段到點）」改成寫出答案日期範圍。
    - CLI：
      - `--from` 預設 `TEST_START`，`--to` 預設 None。
      - 歷史截止日 = `--from`。
      - 模組 docstring 補上這兩個參數。
  - 開發段驗收指令：`python -m app.modules.eta.evaluate --from 2026-10-24 --to 2026-11-06 --workers 8 --out <檔>`

- [ ] **Step 4: 跑全部測試**

  Run: `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`
  Expected: 全部 pass。

- [ ] **Step 5: Commit**

  `git add backend/app/api/schemas.py backend/app/modules/eta/evaluate.py backend/tests/api/test_contract.py backend/tests/eta/test_evaluate.py`

  `git commit -m "feat(eta): add maybe_passed status and dev-range evaluation"`

- [ ] **Step 6: 跑「改版前」的開發段評分（基準線）**

  - 在 `backend/` 下用背景執行：
    ```
    PYTHONIOENCODING=utf-8 $USERPROFILE/venvs/garbagego/Scripts/python.exe -m app.modules.eta.evaluate --from 2026-10-24 --to 2026-11-06 --workers 8 --out ../.superpowers/sdd/2026-12-08-eta-maybe-passed/dev-val-before.md
    ```
  - 約需 40 分鐘。**跑完以前不要改 `service.py`、`baseline.py`、`arrivals.py`**，因為子程序啟動時會載入這些程式碼。這段時間可以先寫 Task 2 的測試。
  - Expected：檔案存在，「可能已過」欄全是 0。記下 full 方法在提前 10 分的誤判已過，以及到點後 10 分的「說沒過」。

### Task 2: 回補記錄 `early_pass_at`

**Files:**
- Create: `backend/app/db/migrations/versions/0004_stop_arrivals_early_pass.py`
- Modify: `backend/app/db/models.py`（`StopArrival`）
- Modify: `backend/app/modules/eta/arrivals.py`
- Modify: `backend/app/core/config.py`（`habit_gap_min`）
- Modify: `backend/tests/conftest.py`（`add_arrival`）
- Test: `backend/tests/eta/test_arrivals.py`、`backend/tests/db/test_schema.py`

**Interfaces:**
- Produces:
  - `stop_arrivals.early_pass_at timestamptz NULL`
  - `Settings.habit_gap_min: int = 10`
  - fixture `add_arrival(stop_id, service_date, arrived_at, evidence_at=None, car="KED-0001", early_pass_at=None)`
- `detect_as_of`、`COUNT_SQL` 的輸出欄位不變。

- [ ] **Step 1: 寫失敗的測試**

  - `test_schema.py`：
    - `test_stop_arrivals_has_early_pass_at`：欄位存在，而且 `nullable is True`。
  - `test_arrivals.py`：
    - `arrival_rows` 多選 `early_pass_at`。
    - `test_interpolates_between_pings` 加 `assert row.early_pass_at is None`。
    - `test_backfill_early_pass_matches_live_pick`：
      ```python
      add_ping(CAR, 0, T(18, 35))       # 0 m, 25 min before the slot
      add_ping(CAR, 0.0007, T(18, 45))  # ~78 m, 15 min before: closer to the slot
      add_ping(CAR, 0, T(19, 0))        # the day's arrival
      detect_arrivals(db_session, MON, MON)
      [row] = arrival_rows(db_session)
      assert row.arrived_at == T(19, 0)
      assert row.early_pass_at == T(18, 45)
      [live] = detect_as_of(db_session, MON, row.arrived_at - timedelta(minutes=10), [stop], [])
      assert live.arrived_at == row.early_pass_at
      ```
    - `test_early_pass_gap_boundary`：
      - 參數化 `[((18, 50), T(18, 50)), ((18, 51), None)]`。
      - 第一筆 ping 在 78 m 處，時間用參數；第二筆在 0 m，19:00。
      - 斷言 `row.early_pass_at` 等於預期值。
  - `conftest.py`：`add_arrival` 加 `early_pass_at=None` 參數，一起寫入。

- [ ] **Step 2: 跑測試，確認失敗**

  Run: `... -m pytest -q tests/eta/test_arrivals.py tests/db/test_schema.py`
  Expected: FAIL（沒有 `early_pass_at` 欄位）。

- [ ] **Step 3: 實作**

  - **Migration 0004**（`revision = "0004"`，`down_revision = "0003"`）：
    - `upgrade()`：`op.add_column("stop_arrivals", sa.Column("early_pass_at", sa.DateTime(timezone=True), nullable=True))`
    - `downgrade()`：刪掉這欄。
  - **Model**：
    - 加 `early_pass_at: Mapped[datetime | None]`。
    - 註解：`# an earlier counted pass a live worker saw habit_gap_min before arrived_at (maybe_passed spec §5.1)`。
  - **Config**：加 `habit_gap_min: int = 10`。
  - **`arrivals.py`**：
    - 把 `_DETECT` 拆成兩段：
      - 共用的 CTE：到 `ok`（= 現在最後 `WHERE` 的兩個條件）為止。
      - 選列語句。
    - 共用一個排序字串：`GREATEST(s0 - arrived_at, arrived_at - s1, interval '0'), d, arrived_at, evidence_at`。
    - `AS_OF_SQL`、`COUNT_SQL` 的結果和現在一樣。
    - `INSERT_SQL` 另外選出 `early_pass_at`：
      - 範圍：同一點的 `ok` 列中，`evidence_at <= arrived_at - make_interval(mins => :gap_early)` 的列。
      - 用同一個排序取第一列，取它的 `arrived_at`。
    - `_params` 加 `gap_early = settings.habit_gap_min`。
    - 模組 docstring 加一句說明 `early_pass_at`。

- [ ] **Step 4: 跑全部測試**

  Run: `... -m pytest -q`
  Expected: 全部 pass。

- [ ] **Step 5: 量回補速度**

  - 只量，不寫入：
    ```
    PYTHONIOENCODING=utf-8 ... -m app.modules.eta.arrivals --from 2026-10-05 --to 2026-11-19 --dry-run
    ```
    這個指令走 `COUNT_SQL`，量的是基準速度。
  - 真正含 `early_pass_at` 的速度要到 Task 5 Step 1 才量得到。
  - 想先試，可以用 `EXPLAIN ANALYZE` 跑單日的 `INSERT_SQL` 的 `SELECT`（日期用 `2026-10-06`），然後 rollback。
  - Expected：單日在 3 秒內。目標是整段 ≤ 120 秒（spec §9）。
  - 太慢的話，`early_pass_at` 改用 window function 算：每個點的 `ok` 列依 `evidence_at` 排序，取符合條件的最佳一列。並記一筆 Ruling。

- [ ] **Step 6: Commit**

  `git add backend/app/db/migrations/versions/0004_stop_arrivals_early_pass.py backend/app/db/models.py backend/app/modules/eta/arrivals.py backend/app/core/config.py backend/tests/conftest.py backend/tests/eta/test_arrivals.py backend/tests/db/test_schema.py`

  `git commit -m "feat(eta): record the earlier pass in the arrival backfill"`

### Task 3: 常繞回來的點

**Files:**
- Modify: `backend/app/modules/eta/baseline.py`
- Modify: `backend/app/core/config.py`
- Test: `backend/tests/eta/test_baseline.py`、`backend/tests/core/test_config.py`

**Interfaces:**
- Consumes：`stop_arrivals.early_pass_at`、`add_arrival(..., early_pass_at=...)`（Task 2）
- Produces：
  - `habit_stops(session: Session, stop_ids: list[int], before: date) -> set[int]`
  - `Settings.habit_min_records = 4`
  - `Settings.habit_rate_min = 0.25`
  - `Settings.habit_hold_min = 10`

- [ ] **Step 1: 寫失敗的測試**

  `test_baseline.py`，`DAY` 和 `weeks_ago` 用現成的。輔助函式 `rec(stop, n, early)`：在 `weeks_ago(n)` 加一筆 19:00 的到點，`early` 為真時 `early_pass_at` = 18:40。

  | 測試 | 資料 | 斷言 |
  |---|---|---|
  | `test_habit_needs_min_records` | 3 筆全部 early | `habit_stops(db_session, [stop], DAY) == set()`；再加 1 筆不 early → `== {stop}`（3/4） |
  | `test_habit_rate_threshold`（參數化） | `(4 筆中 1 筆 early → {stop})`、`(5 筆中 1 筆 early → set())` | 如左 |
  | `test_habit_counts_all_weekdays` | 4 筆分在週一、週二、週三、週四（都在 8 週內），其中 1 筆 early | `== {stop}` |
  | `test_habit_window_uses_before` | 4 筆在 `weeks_ago(1..4)`，其中 1 筆 early | `habit_stops(db_session, [stop], weeks_ago(2)) == set()`（只剩 2 筆）；第 9 週的紀錄不算 |
  | `test_habit_empty_ids` | 無 | `habit_stops(db_session, [], DAY) == set()` |

  `test_config.py`：`test_habit_defaults`，斷言 `(habit_gap_min, habit_min_records, habit_rate_min, habit_hold_min) == (10, 4, 0.25, 10)`。

- [ ] **Step 2: 跑測試，確認失敗**

  Run: `... -m pytest -q tests/eta/test_baseline.py tests/core/test_config.py`
  Expected: FAIL（ImportError `habit_stops`）。

- [ ] **Step 3: 實作**

  - `config.py`：加三個設定，註解寫 `(docs/specs/2026-12-08-eta-maybe-passed-design.md §5.5, §6)`。
  - `baseline.py` 加 `HABIT_SQL` 和 `habit_stops`：
    - 範圍：`service_date >= before - history_weeks` 且 `< before`。
    - **不篩星期幾**。
    - `GROUP BY stop_id`。
    - `HAVING count(*) >= :min_records AND avg(CASE WHEN early_pass_at IS NULL THEN 0 ELSE 1 END) >= :rate`。

- [ ] **Step 4: 跑全部測試**

  Run: `... -m pytest -q`
  Expected: 全部 pass。

- [ ] **Step 5: Commit**

  `git commit -m "feat(eta): find stops where the truck passes early and returns"`

  add 的檔案：`baseline.py`、`config.py`、兩個測試檔。

### Task 4: `estimate_many` 回 `maybe_passed`

**Files:**
- Modify: `backend/app/modules/eta/service.py`
- Modify: `backend/app/modules/recommendation/service.py`（只改 `assess` docstring）
- Modify: `backend/app/modules/agent/service.py`（`SYSTEM_PROMPT`）
- Test: `backend/tests/eta/test_service.py`、`backend/tests/eta/test_evaluate.py`、`backend/tests/recommendation/test_service.py`、`backend/tests/agent/test_service.py`

**Interfaces:**
- Consumes：
  - `habit_stops`、`habit_hold_min`（Task 3）
  - `EtaStatus.maybe_passed`、`EtaEstimate.seen_at`（Task 1）
  - `arrival_pass_after_min`（已存在）
- Produces：`estimate_many` 的行為依 spec §5.2，簽名不變。

- [ ] **Step 1: 寫失敗的測試**（`test_service.py`）

  **新 fixture `habit_stop`：** `stop` 加 4 筆歷史，在 `weeks_ago(1..4)` 的 19:00（週一），其中 1 筆 `early_pass_at` = 18:40。這樣它也有歷史平均：eta、low、high 都是 19:00。

  | 測試 | 設定 | 斷言 |
  |---|---|---|
  | `test_habit_early_pass_is_maybe_passed` | 今天到點 18:44，evidence 18:46；`at` 18:50 | `status == maybe_passed`；`seen_at == T(18, 44)`；`(eta, eta_low, eta_high, method) == (T(19, 0), T(19, 0), T(19, 0), "historical_avg")`；`scheduled_start == T(19, 0)` |
  | `test_habit_maybe_past_eta_high_has_no_eta` | 同上，`at` 19:05 | `maybe_passed`；`seen_at == T(18, 44)`；`eta is None and eta_high is None` |
  | `test_habit_maybe_ends_after_slot_end_plus_45` | 同上，`at` 19:45 / 19:46 | `maybe_passed` / `passed` |
  | `test_habit_late_pass_is_passed`（參數化） | 到點 18:50（剛好 s0 − 10，不算提早）或 18:52；`at` 18:55 | `passed` |
  | `test_non_habit_early_pass_is_passed` | 一般 `stop`，4 筆歷史都沒有 early；今天 18:44；`at` 18:50 | `passed` |
  | `test_habit_respects_history_before` | `habit_stop`，今天 18:44，`at` 18:50，`history_before=weeks_ago(2)` | `passed`（截止日前只剩 2 筆） |
  | `test_use_history_false_ignores_habit` | `habit_stop`，`use_history=False` | `passed` |
  | `test_habit_redetect_from_gps` | `habit_stop`；ping 0.0005（約 55 m）在 18:44；`redetect_today=True`，`at` 18:50 | `maybe_passed`，`seen_at == T(18, 44)` |
  | `test_habit_is_per_stop_in_one_call` | `habit_stop` 加上另一個一般點（`add_stop(2, dlat=0.002, slots=EVENING)`）；兩個都在 18:44 到點；一次 `estimate_many` | 依序 `maybe_passed`、`passed` |
  | `test_maybe_window_uses_slot_end` | 時段 19:00–19:30，沒有歷史、沒有 GPS | `at` 19:30 + high + 1 → `maybe_passed`；`at` 20:15 → `maybe_passed`；`at` 20:16 → `passed` |
  | `test_held_pass_does_not_feed_delay` | `route` fixture；A 是常繞回來的點（4 筆歷史，在 `weeks_ago(1..4)` 18:40，1 筆 early）；今天 A 在 18:25 到點，evidence 18:27；ping 在 0.005、18:55；問 B，`at` 18:56 | B 的 `status == schedule_only`（不是 `live`） |

  **舊測試改寫（spec 改了行為）：**
  - `test_passed_after_eta_high` 改名 `test_maybe_passed_after_eta_high`：
    - `T(19, 1) + high` → `maybe_passed`，`eta is None and seen_at is None`，`scheduled_start == T(19, 0)`。
    - `T(19, 45)` → `maybe_passed`。
    - `T(19, 46)` → `passed`。
  - `test_live_passed_after_shifted_high` 改名 `test_live_maybe_passed_after_shifted_high`：最後一行斷言改成 `maybe_passed`。

  **其他測試檔：**
  - `test_evaluate.py`：
    - `test_evaluate_counts_missed_after_arrival` 的 +30 分斷言改成 `missed == 0`、`missed_maybe == 1`。
    - 新增 `test_evaluate_counts_maybe_before_arrival`：
      - 答案 `2026-11-09 19:25`，沒有 GPS，沒有歷史。
      - 斷言 `scores[("schedule", 10)].maybe == 1` 且 `.false_passed == 0`（19:15 在 `eta_high` 之後、19:45 以前）。
      - 斷言 `missed_maybe[("schedule", 10)] == 1`（19:35）。
      - 斷言 `missed[("schedule", 30)] == 0` 且 `missed_maybe[("schedule", 30)] == 0`（19:55 → `passed`）。
  - `recommendation/test_service.py`：`test_recommend_excludes_maybe_passed`：
    - 點 1：時段 19:00，近。
    - 點 2：`dlat=0.002`，時段 19:30。
    - `at` 19:15。
    - 斷言推薦的 id 只有點 2。
  - `agent/test_service.py`：`test_system_prompt_explains_maybe_passed`，斷言 `"maybe_passed" in SYSTEM_PROMPT`。

- [ ] **Step 2: 跑測試，確認失敗**

  Run: `... -m pytest -q tests/eta tests/recommendation tests/agent`
  Expected: 新測試和改寫的測試 FAIL，其他 pass。

- [ ] **Step 3: 實作**（`service.py`）

  - 新增 `_held(r, habit: set[int], day: date, at: datetime) -> bool`：
    - 條件 1：`r.stop_id in habit`。
    - 條件 2：`r.arrived_at < combine(day, r.start_time) - habit_hold_min`。
    - 條件 3：`at <= combine(day, r.end_time) + arrival_pass_after_min`。
    - 三個都成立才回 True。
  - 拿到 `today` 之後：
    - 呼叫 `habit = habit_stops(session, sorted(set(ids) | {r.stop_id for r in today}), before) if use_history else set()`。
    - `before` 的算法要提到這之前。
    - `held = {r.stop_id for r in today if _held(...)}`。
  - `car_arrivals` 跳過 `held` 裡的點（spec §5.2.1）。
  - 每個點的判斷：
    1. 今天有到點，而且不在 `held` → `passed`。
    2. 否則照現在的流程算 `baseline`、`status`、`data_time`。
    3. 在 `held` 裡：
       - `at <= baseline.high` → `_estimate(...)`，但 `status=maybe_passed`、`seen_at=r.arrived_at`。
       - 否則 → 只帶 `status`、`seen_at`、`scheduled_*`。
    4. 不在 `held`，而且 `at > baseline.high`：
       - `at <= sched[1] + arrival_pass_after_min` → `maybe_passed`，只帶 `scheduled_*`。
       - 否則 → `passed`。
    5. 其他情況照舊。
  - `_estimate` 加參數 `seen_at: datetime | None = None`。
  - 模組 docstring 加一句：`maybe_passed` 規則見 `docs/specs/2026-12-08-eta-maybe-passed-design.md §5.2`。
  - `recommendation/service.py`：`assess` docstring 改成 `eta must not be passed / maybe_passed / no_data`。`maybe_passed` 不在 `STATUS_ORDER` 裡，所以已經會被排除。
  - `agent/service.py` 的 `SYSTEM_PROMPT`，在 ETA 那行後面加一行：
    `- ETA 的 status 是 maybe_passed 時，說「車可能已經過了，不確定」：有 seen_at 就說幾點看到車經過，有 eta 就說可能幾點回來。不要說成已經過了，也不要說成還沒來。`

- [ ] **Step 4: 跑全部測試**

  Run: `... -m pytest -q`
  Expected: 全部 pass。

- [ ] **Step 5: Commit**

  `git commit -m "feat(eta): answer maybe_passed when a pass is not proof"`

  add 的檔案：三個 service 和四個測試檔。

### Task 5: 本機資料庫、開發段驗收、測試段評分

**Files:** 不改程式碼。輸出放 `.superpowers/sdd/2026-12-08-eta-maybe-passed/`。

- [ ] **Step 1: 升級本機資料庫，重新回補**

  - 在 repo 根目錄跑 `docker compose up -d --build api`。api 啟動時會跑 `alembic upgrade head`，會加上 0004。
  - 在 `backend/` 下計時：
    ```
    PYTHONIOENCODING=utf-8 ... -m app.modules.eta.arrivals --from 2026-10-05 --to 2026-11-19
    ```
  - Expected：
    - 回補前先記下 `SELECT count(*) FROM stop_arrivals`。回補後筆數要一樣（只多一欄，不改到點；開發段應是 229,322 筆，見 `docs/research/eta-arrivals.md`）。
    - 時間 ≤ 120 秒。超過就記 Ruling，再回 Task 2 Step 5 的方案。
  - 再用 SQL 檢查開發段 `early_pass_at IS NOT NULL` 的比例：
    ```
    SELECT avg((early_pass_at IS NOT NULL)::int) FROM stop_arrivals WHERE service_date < '2026-11-07'
    ```
    Expected：約 13.6%（離線掃描 `r3_repeat_all.py` 的數字）。差超過 1 個百分點就停下來查。

- [ ] **Step 2: 跑「改版後」的開發段評分**

  - 指令同 Task 1 Step 6，輸出改成 `dev-val-after.md`。
  - 和 `dev-val-before.md` 比較 full 方法（spec §8.2）：

    | 條件 | 門檻 |
    |---|---|
    | 提前 10 分的誤判已過 | after ≤ before ÷ 2 |
    | 到點後 10 分「說沒過」 | after − before ≤ 0.5 個百分點 |
    | 到點後 10 分「說可能已過」 | ≤ 4% |

  - **任何一條沒過：停下來，把數字回報給使用者。不要自己改參數。**

- [ ] **Step 3: 跑測試段評分（只跑一次）**

  - 只有 Step 2 全部通過才跑。
  - 指令：
    ```
    PYTHONIOENCODING=utf-8 ... -m app.modules.eta.evaluate --workers 8 --out ../.superpowers/sdd/2026-12-08-eta-maybe-passed/test-after.md --charts ../docs/research/img
    ```
  - 約需 40 分鐘。跑完不調參數。

### Task 6: 文件

**Files:**
- Modify: `docs/research/eta-evaluation.md`
- Modify: `docs/architecture/api-reference.md`
- Modify: `docs/architecture/backend-architecture.md`
- Modify: `docs/specs/2026-12-07-eta-design.md`（§4.4）
- Modify: `docs/specs/2026-12-08-recommendation-design.md`
- Modify: `docs/specs/2026-12-08-eta-maybe-passed-design.md`（狀態）
- Modify: `DESIGN.md`（ETA 列、Evaluation 列、changelog v0.14）
- Modify: `docs/research/img/eta-*.svg`、`docs/research/img/eta-*.png`（Step 3 產生的圖）

- [ ] **Step 1: 寫文件**

  | 檔案 | 改什麼 |
  |---|---|
  | `eta-evaluation.md` | 加一節「maybe_passed（2026-12-08）」：開發段改版前後並列、測試段新數字和舊數字（16.9%）並列。<br>寫清楚三件事：<br>1. 硬誤判和「可能已過」分開算。<br>2. 開發段後 2 週已用來挑參數。<br>3. 沒偵測到到點的（點、日期）測不到 B 的代價。<br>圖要更新。 |
  | `api-reference.md` | ETA 判斷順序那列照 spec §5.2 改；status 表加 `maybe_passed`（不推薦）；回應範例加一個 `maybe_passed`（有 `seen_at`） |
  | `backend-architecture.md` | `status` 列加 `maybe_passed`；判斷順序那行照 §5.2 改；推薦段寫 `maybe_passed` 也直接排除 |
  | `eta-design.md` §4.4 | 判斷順序改成指向新 spec §5.2，並寫一行摘要 |
  | `recommendation-design.md` | 排除條件加 `maybe_passed` |
  | `maybe-passed spec` | 狀態改成「已實作（日期）；計畫路徑；評分結果摘要」 |
  | `DESIGN.md` | ETA、Evaluation 兩列寫進新規則和數字；changelog 加 v0.14。用 Global Constraints 的方法只 stage 自己的部分 |

- [ ] **Step 2: 確認**

  - 用 Grep 找 `passed` 在 `docs/architecture/` 的出現處，確認每個列出 status 的地方都有 `maybe_passed`。
  - `git diff --cached --stat` 不能出現 `opendata-api-check.md`、`docs/proposal/`、`期末專題.md`。

- [ ] **Step 3: Commit**

  `git commit -m "docs(eta): document maybe_passed and its evaluation"`
