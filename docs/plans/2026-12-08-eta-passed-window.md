# ETA「誤判已過」修正 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 到點只算落在「表定開始 −30 分～結束 +45 分」內的經過，並選時間上最接近表定的那次；評分加上「漏報已過」，重跑後更新文件。

**Architecture:** 只改 `eta/arrivals.py` 的 `_DETECT` SQL（回補、上線、評分共用）和兩個設定。`evaluate.py` 多問「到點後 10、30 分」兩組題目。之後重新回補本機 `stop_arrivals`、用開發段重算表定偏差、重跑測試段評分。

**Tech Stack:** Python 3、SQLAlchemy 2、PostGIS、pytest（importlib 模式）。

**Spec:** `docs/specs/2026-12-08-eta-passed-window-design.md`

## Global Constraints

- 參數只用開發段（`service_date` < 2026-11-07）決定；測試段只跑一次評分，評分後**不再調**（`DESIGN.md` §8.1）。
- API 格式不變，`passed` 的意思不變。
- 設定值放 `backend/app/core/config.py`，不寫死在 SQL。
- `DESIGN.md` 有別人未 commit 的改動（d1～d7 那列）：只 stage 自己的段落（`git hash-object -w` + `git update-index --cacheinfo`）。不要 commit `docs/research/opendata-api-check.md`、`docs/proposal/*`、`期末專題.md`。
- Commit message 英文、Conventional Commits，結尾 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。
- 指令：`PY` = `$USERPROFILE/venvs/garbagego/Scripts/python.exe`，在 `backend/` 下跑；CLI 要 `PYTHONIOENCODING=utf-8`。

## Review Focus

1. **跨午夜的時段**（表定 23:40，00:10 經過）：窗的計算要用服務日期 + 表定時刻（臺北），不能因為跨日就不算 → Task 1 沿用 `test_late_night_slot_keeps_service_date`（00:10 是結束後 30 分，仍在 +45 內）。
2. **同一天有兩個一般垃圾時段的點**：靠近任一個時段的經過都算，選時間上最接近的那個時段 → Task 1 `test_two_slots_pass_near_either_counts`。
3. **經過時間在窗內、但連成那段的兩筆 GPS 在窗外**：看插值後的 `arrived_at`，不看 GPS 時間 → Task 1 `test_pass_window_uses_interpolated_time`。
4. **上線判斷和回補要一致**：`detect_as_of` 用同一段 SQL，窗外的早經過不能讓它判 `passed` → Task 1 `test_detect_as_of_ignores_pass_before_window`。
5. **校正不能碰測試段**：表定偏差只用 `service_date` < 2026-11-07 → Task 3 Step 2 的查詢要有這個條件，並寫進 `eta-arrivals.md`。

---

### Task 1: 到點只算表定時段附近、選時間最近的那次

**Files:**
- Modify: `backend/app/core/config.py:46-48`
- Modify: `backend/app/modules/eta/arrivals.py`（`_DETECT`、`_params`、模組 docstring）
- Test: `backend/tests/eta/test_arrivals.py`、`backend/tests/core/test_config.py`

**Interfaces:**
- Produces：設定 `arrival_pass_before_min: int = 30`、`arrival_pass_after_min: int = 45`。`detect_arrivals`、`detect_as_of` 的簽名不變，回傳欄位不變。

- [ ] **Step 1: 寫失敗的測試**

  `test_arrivals.py`（沿用檔內的 `T`、`CAR`、`EVENING`、`stop` fixture；表定 19:00，所以窗是 18:30～19:45；抓 GPS 的範圍仍是 18:00～20:30）：

  ```python
  def test_pass_before_window_is_ignored(db_session, stop, add_ping):
      add_ping(CAR, -0.002, T(18, 15))   # passes at 18:20: inside the GPS range, before 18:30
      add_ping(CAR, 0.002, T(18, 25))
      assert detect_arrivals(db_session, MON, MON) == 0

  @pytest.mark.parametrize("first,counts", [((19, 35), 1), ((19, 50), 0)])  # passes at 19:40 / 19:55
  def test_pass_after_window(db_session, stop, add_ping, first, counts):
      add_ping(CAR, -0.002, T(*first))
      add_ping(CAR, 0.002, T(*first) + timedelta(minutes=10))
      assert detect_arrivals(db_session, MON, MON) == counts

  # Both first pings are before 18:30; only the interpolated pass time decides.
  @pytest.mark.parametrize("first,counts", [((18, 20), 0), ((18, 26), 1)])  # passes at 18:27 / 18:33
  def test_pass_window_uses_interpolated_time(db_session, stop, add_ping, first, counts):
      add_ping(CAR, -0.002, T(*first))
      add_ping(CAR, 0.002, T(*first) + timedelta(minutes=14))
      assert detect_arrivals(db_session, MON, MON) == counts

  def test_picks_pass_closest_to_slot_time(db_session, stop, add_ping):
      add_ping(CAR, 0, T(18, 40))        # 0 m, 20 min before the slot
      add_ping(CAR, 0.0007, T(19, 10))   # ~78 m, 10 min after: closer in time wins
      detect_arrivals(db_session, MON, MON)
      [row] = arrival_rows(db_session)
      assert row.arrived_at == T(19, 10)

  def test_two_slots_pass_near_either_counts(db_session, add_stop, add_ping):
      sid = add_stop(1, dlat=0, slots=[(1, "general", time(8, 0), time(8, 0)), (1, "general", time(19, 0), time(19, 0))])
      add_ping(CAR, 0, T(8, 20))         # in the 08:00 window, far outside the 19:00 one
      detect_arrivals(db_session, MON, MON)
      [row] = arrival_rows(db_session)
      assert (row.stop_id, row.arrived_at) == (sid, T(8, 20))

  def test_detect_as_of_ignores_pass_before_window(db_session, stop, add_ping):
      add_ping(CAR, 0, T(18, 10))        # a drive-by before 18:30
      assert detect_as_of(db_session, MON, T(18, 50), [stop], []) == []
  ```

  `test_pass_window_uses_interpolated_time` 的第二組：如果加了新 GPS 後，連段方式讓測試變得不清楚，就改用只有一對 GPS（18:26／18:40）的新測試，斷言 18:33 被算到點；重點是「GPS 18:26 在窗外，插值 18:33 在窗內，要算」。

  改既有的 `test_detect_as_of_ignores_later_pings`：新規則下整天會選時間最近的那次，所以把兩次經過改成「早的離表定遠、晚的剛好在表定」：

  ```python
  def test_detect_as_of_ignores_later_pings(db_session, stop, add_ping):
      add_ping(CAR, 0.0007, T(18, 40))  # ~78 m, first pass (20 min before the slot)
      add_ping(CAR, 0, T(19, 0))        # on the slot: the day's arrival
      detect_arrivals(db_session, MON, MON)
      [full_day] = arrival_rows(db_session)
      assert full_day.arrived_at == T(19, 0)
      [row] = detect_as_of(db_session, MON, T(18, 50), [stop], [])
      assert (row.stop_id, row.arrived_at, row.evidence_at) == (stop, T(18, 40), T(18, 40))
      assert detect_as_of(db_session, MON, T(18, 35), [stop], []) == []
  ```

  `tests/core/test_config.py` 加：

  ```python
  def test_arrival_pass_window_defaults():
      # docs/specs/2026-12-08-eta-passed-window-design.md §4
      s = get_settings()
      assert (s.arrival_pass_before_min, s.arrival_pass_after_min) == (30, 45)
  ```

- [ ] **Step 2: 跑測試，確認失敗**

  執行：`PY -m pytest tests/eta/test_arrivals.py tests/core/test_config.py -q`
  預期：新測試 FAIL（窗外的經過目前會被算到點；設定沒有新欄位）。本來就該算的情況（`test_pass_after_window[first0]`、`test_pass_window_uses_interpolated_time[first1]`、`test_two_slots_pass_near_either_counts`、`test_late_night_slot_keeps_service_date`）現在就會過，照常過。

- [ ] **Step 3: 實作**

  - `config.py`：在 `arrival_window_after_min` 下面加 `arrival_pass_before_min: int = 30`、`arrival_pass_after_min: int = 45`，註解寫「只有經過時間在表定開始 −30 ～ 結束 +45 才算到點（docs/specs/2026-12-08-eta-passed-window-design.md）」。原本的 60／90 改註解成「抓 GPS 的範圍」，數值不動。
  - `_params`：多傳 `pass_before`、`pass_after`。
  - `_DETECT`：
    - `cand` 多帶兩欄：`s0 = (CAST(:day AS date) + sc.start_time) AT TIME ZONE 'Asia/Taipei'`、`s1` 同理用 `end_time`；一路帶到 `scored`。
    - 最後的 `WHERE` 加：`arrived_at BETWEEN s0 - make_interval(mins => :pass_before) AND s1 + make_interval(mins => :pass_after)`。
    - `ORDER BY` 改成：`stop_id, GREATEST(s0 - arrived_at, arrived_at - s1, interval '0'), d, arrived_at, evidence_at`（先比時間上離表定多遠，再比距離）。
    - 上方註解改成新規則。
  - 模組 docstring 改成新規則（只算窗內經過、選時間最近的那次）。

- [ ] **Step 4: 跑測試，確認通過**

  執行：`PY -m pytest -q`
  預期：全部 PASS。如果 `tests/eta/test_service.py`、`tests/eta/test_api.py` 或 `tests/recommendation/` 有既有測試因為 GPS 放在新窗外而失敗：只有在那個測試要測的不是「窗」本身時，才把 GPS 時間移進窗內，並在 ledger 記 Ruling。

- [ ] **Step 5: Commit**

  ```bash
  git add backend/app/core/config.py backend/app/modules/eta/arrivals.py backend/tests/eta/test_arrivals.py backend/tests/core/test_config.py
  git commit -m "fix(eta): count only passes near the slot time as arrivals"
  ```

---

### Task 2: 評分加「漏報已過」

**Files:**
- Modify: `backend/app/modules/eta/evaluate.py`
- Test: `backend/tests/eta/test_evaluate.py`

**Interfaces:**
- Produces：`AFTER_MIN = (10, 30)`；`Result.missed: dict[tuple[str, int], int]`（(方法, 到點後幾分) → 沒回 `passed` 的題數，key 用正數 10、30）。`Replies` 的 lead 變成有正負：正 = 到點前（不變），負 = 到點後；問題時間一律是 `arrived_at − lead`。所以 `ask()` 只要多跑 `-10`、`-30` 兩個 lead，`evaluate_parallel` 的合併不用改。`render` 多一個表。

- [ ] **Step 1: 寫失敗的測試**

  ```python
  def test_evaluate_counts_missed_after_arrival(db_session, add_stop, add_arrival):
      # No GPS at all: only the schedule can say passed (slot 19:00, eta_high = 19:00 + schedule_offset_high_min 23).
      monday = date(2026, 11, 9)
      sid = add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])
      add_arrival(sid, monday, T(19, 5))
      result = evaluate(db_session)
      assert result.missed[("schedule", 10)] == 1   # asked 19:15, before 19:23 -> still an ETA
      assert result.missed[("schedule", 30)] == 0   # asked 19:35 -> passed
      assert "漏報已過" in render(result, "python -m app.modules.eta.evaluate")

  def test_evaluate_seen_pass_is_not_missed(db_session, add_stop, add_arrival, add_ping):
      monday = date(2026, 11, 9)
      sid = add_stop(1, dlat=0, slots=[(1, "general", time(19, 0), time(19, 0))])
      add_ping("KED-0001", -0.002, T(19, 0))
      add_ping("KED-0001", 0.002, T(19, 10))  # pass at 19:05, seen at 19:10
      add_arrival(sid, monday, T(19, 5))
      result = evaluate(db_session)
      assert result.missed[("schedule", 10)] == 0
  ```

  既有的 `test_evaluate_end_to_end` 不改；`charts` 只畫到點前的題目，`error_cdf_svg` 的 polyline 數仍是 9。

- [ ] **Step 2: 跑測試，確認失敗**

  執行：`PY -m pytest tests/eta/test_evaluate.py -q`
  預期：新測試 FAIL（`Result` 沒有 `missed`）。

- [ ] **Step 3: 實作**

  - `ask()`：迴圈跑 `LEADS_MIN + tuple(-m for m in AFTER_MIN)`，其他照舊（捨去到整分鐘、同一分鐘共用一次 `estimate_many`、三種設定、`redetect_today=True`）。`Replies` 的註解改成「lead > 0 到點前，< 0 到點後」。
  - `summarize()`：`missed[(name, m)] = replies[(name, -m)] 裡 status != passed 的題數`。`scores`／`common`／`statuses`／`errors` 只跑 `LEADS_MIN`，不變。
  - `render()`：在「各方法自己答得出來的」後面加：
    `## 車走了之後（漏報已過）`，表頭 `| 方法 | 到點後 | 問題 | 漏報已過 |`，數字格式同誤判已過（`1,234（5.6%）`）。
  - 模組 docstring：寫上到點後 10、30 分的題目和「漏報已過」的定義。

- [ ] **Step 4: 跑測試，確認通過**

  執行：`PY -m pytest -q`
  預期：全部 PASS。

- [ ] **Step 5: Commit**

  ```bash
  git add backend/app/modules/eta/evaluate.py backend/tests/eta/test_evaluate.py
  git commit -m "feat(eta): report missed passed after the arrival"
  ```

---

### Task 3: 重新回補、重算表定偏差

**Files:**
- Modify: `backend/app/core/config.py:53-55`（只在數字變了時）
- Modify: `docs/research/eta-arrivals.md` §3、§4

**Interfaces:**
- Consumes：Task 1 的新規則。
- Produces：本機 `stop_arrivals` 是新規則的結果；`schedule_offset_low_min`／`schedule_offset_high_min` 是新開發段的 P10／P90。

- [ ] **Step 1: 回補（寫入本機資料庫）**

  先確認 Docker 的 Postgres 有開。
  執行：`cd backend && PYTHONIOENCODING=utf-8 PY -m app.modules.eta.arrivals --from 2026-10-05 --to 2026-11-19`
  預期：每天印出筆數，沒有錯誤。總筆數比舊的少（舊的開發段 240,107 筆；spec §8 估計約 4.5% 的（點、日期）會沒有到點）。記下開發段和測試段各幾筆。

- [ ] **Step 2: 只用開發段算偏差**

  寫一次性的 SQL（用 `HOST_DATABASE_URL`，唯讀），算法同 `eta-arrivals.md` §4：
  - 範圍：`stop_arrivals.service_date < '2026-11-07'`。
  - 每筆到點配它當天的一般垃圾時段（`collection_schedules.kind = 'general'`、`day_index = ISODOW(service_date)`，對應見 `config.schedule_day_index_to_iso_weekday`，目前是 1:1）；一天有兩個時段時，取時間上最接近的那個（同 Task 1 的排序）。
  - 算：`到點 − 表定開始` 的 P10、中位數、P90；`到點 − 表定結束` 的 P90（分鐘，`percentile_cont`）。
  預期：印出 4 個數字和筆數。

- [ ] **Step 3: 更新設定（只在數字變了時）**

  `schedule_offset_low_min = round(P10 開始)`、`schedule_offset_high_min = round(P90 結束)`。上面的註解改成新的日期和筆數。數字沒變就不動設定，只在文件寫「重算後不變」。
  執行：`PY -m pytest -q`
  預期：全部 PASS。有測試寫死 −16／+23 而失敗時，改成讀設定值，並記 Ruling。

- [ ] **Step 4: 更新 `eta-arrivals.md`**

  - §3 回補：新的筆數、日期、規則（窗 −30／+45，選時間最近）。
  - §4 表定偏差：新的 4 個數字和筆數；舊數字留一行「舊規則（2026-12-07）：−16.37／+0.84／+26.64／+22.65」。
  - 開頭的日期／狀態加一行 2026-12-08 重跑。

- [ ] **Step 5: Commit**

  ```bash
  git add backend/app/core/config.py docs/research/eta-arrivals.md
  git commit -m "chore(eta): backfill arrivals and recalibrate offsets with the slot window"
  ```
  （設定沒變就只 add 文件。）

---

### Task 4: 重跑評分、更新文件

**Files:**
- Modify: `docs/research/eta-evaluation.md`、`docs/research/img/eta-error-cdf.svg`、`docs/research/img/eta-by-lead.svg`
- Modify: `docs/specs/2026-12-07-eta-design.md` §4.1、§4.6
- Modify: `docs/specs/2026-12-08-eta-passed-window-design.md`（狀態）
- Modify: `DESIGN.md`（只 stage 自己的段落）

- [ ] **Step 1: 跑測試段評分**

  執行（約 30 分鐘，放背景）：
  `cd backend && PYTHONIOENCODING=utf-8 PY -m app.modules.eta.evaluate --workers 8 --out <workspace>/eval-2026-12-08b.md --charts ../docs/research/img`
  預期：跑完印出表格。到點前 10 分的誤判已過明顯低於 22.5%（spec 預期約 15% 以下）；有「漏報已過」的表。**不管結果好不好，都不再調參數。**

- [ ] **Step 2: 更新 `eta-evaluation.md`**

  - 開頭：日期加「2026-12-08 第二版：到點只算表定 −30／+45 內的經過（`docs/specs/2026-12-08-eta-passed-window-design.md`）」；指令照實際跑的寫。
  - §1 表格：答案改成「那天時間上最接近表定、且在窗內的經過」；加一列「漏報已過」的定義。
  - §2 結論：用新數字重寫；並列一行舊規則的誤判已過（10 分 22.5%、30 分約 9～11%、60 分約 2～3%），標「舊規則」。寫清楚：答案的定義變了，前後兩版的 MAE 不是同一份答案。
  - §4～§7：換成新的程式輸出原文（含新的漏報表）。
  - §8 限制：加「R2 下仍有時段內重複經過、車在附近慢慢晃造成的誤判，見 spec §7」。

- [ ] **Step 3: 更新設計文件**

  - `2026-12-07-eta-design.md` §4.1 第 1、3 點：寫新的窗和「選時間最近」，連到新 spec。§4.6 評分加「到點後 10、30 分，漏報已過」。
  - 新 spec 狀態 → `已實作（2026-12-08）`，連到本計畫和 `eta-evaluation.md`。
  - `DESIGN.md`：changelog 在最後一個版本列（`| v0.12 |`）後面加 `v0.13`：到點規則、新的誤判／漏報數字、連 spec。ETA 那列的狀態如果有寫數字或規則，一起更新。只 stage 自己的段落（見 Global Constraints）。

- [ ] **Step 4: 檢查並 Commit**

  執行：`git diff --cached --stat`
  預期：只有上面列的檔案；`DESIGN.md` 只有自己的段落。

  ```bash
  git commit -m "docs(eta): re-evaluate with the slot-window arrival rule"
  ```
