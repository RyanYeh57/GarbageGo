# AI 助理查別天（`day_schedule`）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/chat` 新增工具 `day_schedule(date, radius_m)`。它回傳附近收運點在指定那一天幾點到，每站標 `actual` / `estimated` / `seen` / `none`。

**Architecture:** `eta/service.py` 新增 `day_relation()`、`day_arrivals()`：重用 `TODAY_SQL`、`habit_stops`、`_held`、`historical_baselines`、`schedule_baseline`，不動 `estimate_many`。`agent/tools.py` 新增工具定義、日期檢查、`run_tool` 分支；`agent/service.py` 的系統提示加規則。

**Tech Stack:** Python 3.12、FastAPI、SQLAlchemy 2.0、PostgreSQL/PostGIS、pytest。不新增套件。

**Spec:** `docs/specs/2026-12-17-chat-day-schedule-design.md`

## Global Constraints

- 分支：`feat/chat-day-schedule`（從 `main` 開）。
- 不新增依賴。
- 不改 `estimate_many`、`recommend`、`recommend_stops`、`nearby_stops` 的行為；現有測試全部照過。
- 可查範圍：`day_schedule_earliest = date(2026, 10, 5)` 到 `at` 的臺北日期 + `day_schedule_future_days = 7`，兩端都包含。
- 日期一律用臺北時區（`app.core.clock.TAIPEI`）；`relation` 用 `now.astimezone(TAIPEI).date()` 比較。
- 「今天」從不出現 `estimated`；「過去／未來」從不出現 `seen` / `none`。
- 交給 Claude 的內容照舊經過 `strip_coords`；`agent` 不寫 SQL。
- 不要 stage 開工前就存在的未提交變更：`DESIGN.md` 原有改動、`docs/research/opendata-api-check.md`、`docs/proposal/*`、`docs/final/`、`layout/`、`期末專題.md`。改 `DESIGN.md` 時只 stage 自己改的那一列（做法見 Task 3）。
- Commit message 英文、Conventional Commits，結尾加 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。
- 跑測試：虛擬環境內 `cd backend`；DB 測試需要 Docker Desktop 開著。

## Review Focus

1. **Claude 傳非標準日期**（`2026/12/08`、`2026-2-3`、`20261208`、`2026-02-30`、`明天`）→ `ToolError`，訊息含可查範圍。注意：Python 3.12 的 `date.fromisoformat` 會接受 `20261208`，所以先用 regex `\d{4}-\d{2}-\d{2}` 檢查格式（Task 2 `test_parse_day_rejects`）。
2. **範圍邊界**：剛好 10-05、剛好 +7 天要過；10-04、+8 天要拒絕（Task 2 `test_parse_day_range_edges`）。
3. **臺北深夜的 `now`**：`2026-12-07T23:30+08:00` 的 UTC 日期是 12-07，但 `00:30+08:00` 的 UTC 日期是前一天。`relation` 必須用臺北日期判斷（Task 1 `test_day_relation_uses_taipei_date`）。
4. **過去某天的推測偷看當天以後的資料**：`day` 之後的紀錄不能影響推測（Task 1 `test_past_estimate_ignores_later_days`）。
5. **同一站同一天有兩台車的紀錄** → 取最早（Task 1 `test_actual_takes_earliest`）。

---

### Task 1: `eta` 模組的 `day_relation()` 與 `day_arrivals()`

**Files:**
- Modify: `backend/app/core/config.py`（ETA 設定區，`history_weeks` 附近）
- Modify: `backend/app/api/schemas.py`（`EtaEstimate` 後面）
- Modify: `backend/app/modules/eta/service.py`（檔尾新增）
- Create: `backend/tests/eta/test_day_arrivals.py`
- 一起 commit：`docs/specs/2026-12-17-chat-day-schedule-design.md`、本計畫檔

**Interfaces:**
- Produces:
  - `config.Settings.day_schedule_earliest: date = date(2026, 10, 5)`、`day_schedule_future_days: int = 7`
  - `schemas.ArrivalSource(str, Enum)`：`actual`、`estimated`、`seen`、`none`
  - `schemas.DayArrival(BaseModel)`：`source: ArrivalSource`；`arrived_at`、`seen_at`、`eta`、`eta_low`、`eta_high: TaipeiDatetime | None = None`；`method: str | None = None`
  - `eta.service.day_relation(day: date, now: datetime) -> Literal["past", "today", "future"]`
  - `eta.service.day_arrivals(session: Session, stop_ids: list[int], day: date, now: datetime) -> dict[int, DayArrival]`：只回傳那天有一般垃圾時段的可見站；國定假日回 `{}`

規則（spec §4.2）：

| relation | 有非 held 紀錄 | 只有 held 紀錄 | 沒紀錄 |
|---|---|---|---|
| past | `actual`，最早 `arrived_at` | `actual`（過去不判 held） | `estimated`，history `before=day` |
| today | `actual`，最早非 held `arrived_at` | `seen`，最早 held `arrived_at` 當 `seen_at` | `none` |
| future | —（不查紀錄） | — | `estimated`，history `before=now 的臺北日期` |

紀錄一律用 `TODAY_SQL`（`cars=[]`、`at=now`），所以 `evidence_at > now` 的紀錄自動排除。`estimated` 用 `historical_baselines(...).get(id) or schedule_baseline(day, start, end)`，`method` 取 `Baseline.method`。

- [ ] **Step 1: 開分支**

```bash
git switch -c feat/chat-day-schedule
```

- [ ] **Step 2: 寫失敗的測試** `backend/tests/eta/test_day_arrivals.py`

用 `add_stop`、`add_arrival` fixture；`DAY = date(2026, 11, 2)`（週一）、`EVENING = [(1, "general", time(19, 0), time(19, 0))]`；habit 歷史照 `tests/eta/test_service.py:276` 的 `add_history` 做法建。

```python
def test_day_relation_uses_taipei_date():
    late = datetime(2026, 12, 8, 0, 30, tzinfo=TAIPEI)  # UTC is still 12-07
    assert day_relation(date(2026, 12, 8), late) == "today"
    assert day_relation(date(2026, 12, 7), late) == "past"
    assert day_relation(date(2026, 12, 9), late) == "future"

def test_past_record_is_actual(...):        # arrival 19:05 on DAY, now = DAY + 3 days
    assert r.source == ArrivalSource.actual and r.arrived_at == T(19, 5)
    assert r.eta is None and r.seen_at is None

def test_actual_takes_earliest(...):        # cars A 19:10 and B 19:02 on DAY
    assert r.arrived_at == T(19, 2)

def test_past_without_record_uses_history(...):   # 3 Mondays before DAY at 19:00/19:10/19:20
    assert (r.source, r.eta, r.eta_low, r.eta_high, r.method) == (ArrivalSource.estimated, T(19, 10), T(19, 0), T(19, 20), "historical_avg")

def test_past_without_history_uses_schedule(...):
    assert r.source == ArrivalSource.estimated and r.method == "schedule"

def test_past_estimate_ignores_later_days(...):   # 3 arrivals on DAY+1w, +2w, +3w only
    assert r.method == "schedule"

def test_past_held_record_still_actual(...):      # habit stop, early pass at 18:44 on DAY
    assert r.source == ArrivalSource.actual and r.arrived_at == T(18, 44)

def test_today_record_is_actual(...):       # now = T(19, 30), arrival 19:05 evidence 19:06
    assert r.source == ArrivalSource.actual

def test_today_future_evidence_is_none(...):  # now = T(19, 5), arrival 19:03 evidence 19:10
    assert r.source == ArrivalSource.none

def test_today_held_is_seen(...):           # habit stop, arrival 18:44 evidence 18:46, now T(18, 50)
    assert r.source == ArrivalSource.seen and r.seen_at == T(18, 44) and r.arrived_at is None

def test_today_never_estimated(...):        # history exists, no record today, now T(18, 0)
    assert r.source == ArrivalSource.none and r.eta is None

def test_future_is_estimated_from_history_before_today(...):  # now = DAY 12:00, day = DAY + 7 days
    assert r.source == ArrivalSource.estimated

def test_stop_without_slot_that_day_is_left_out(...):   # slot only on day_index 2
    assert day_arrivals(db_session, [sid], DAY, now) == {}

def test_holiday_is_empty(...):             # 2026-10-10 Saturday with a Saturday slot
    assert day_arrivals(...) == {}
```

- [ ] **Step 3: 跑測試，確認失敗**

Run: `pytest tests/eta/test_day_arrivals.py -q`
Expected: FAIL（`ImportError: cannot import name 'day_arrivals'`）

- [ ] **Step 4: 加設定、schema，實作 `day_relation()`、`day_arrivals()`**

照上方 Interfaces 與規則表。今天的 held 判斷：`habit = habit_stops(session, ids, day)`，再用 `_held(r, habit, day, now)`。

- [ ] **Step 5: 跑測試，確認通過**

Run: `pytest tests/eta -q`
Expected: 全部 PASS（新測試 + 原有 eta 測試）

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/config.py backend/app/api/schemas.py backend/app/modules/eta/service.py backend/tests/eta/test_day_arrivals.py docs/specs/2026-12-17-chat-day-schedule-design.md docs/plans/2026-12-17-chat-day-schedule.md
git commit -m "feat(eta): add day_arrivals for actual or estimated arrival times on any day"
```

---

### Task 2: `day_schedule` 工具與系統提示

**Files:**
- Modify: `backend/app/modules/agent/tools.py`（`TOOLS`、新 args model、`parse_day`、`run_tool`）
- Modify: `backend/app/modules/agent/service.py:19-27`（`SYSTEM_PROMPT`）
- Modify: `backend/tests/agent/test_tools.py`（含 `test_tools_have_no_location_inputs` 的名稱集合）
- Modify: `backend/tests/agent/test_service.py`（系統提示測試）

**Interfaces:**
- Consumes: Task 1 的 `day_relation`、`day_arrivals`、`DayArrival`、兩個設定
- Produces:
  - `tools.parse_day(text: str, at: datetime) -> date`：格式錯或超出範圍時 raise `ToolError`，訊息含 `可查 {earliest} 到 {latest}`
  - `TOOLS` 第 3 個：`name = "day_schedule"`，`input_schema.properties = {date (string, required), radius_m (integer 100～1000)}`，`additionalProperties: False`
  - `run_tool(..., "day_schedule", ...)` 回傳 `{"date": "YYYY-MM-DD", "weekday": int, "relation": str, "message": str | None, "stops": [{"stop": StopCandidate JSON, "arrival": DayArrival JSON}]}`

`run_tool` 流程（spec §4.2）：
1. `day = parse_day(a.date, at)`
2. `day` 在 `national_holidays` → `message = "那天是國定假日，停止沿街收運，請查環保局國定假日定點班表"`，`stops = []`
3. `gis.find_nearby_stops(session, lat=lat, lon=lon, radius_m=a.radius_m, at=datetime.combine(day, time(0), TAIPEI), limit=None)`，留 `today_slots` 含 `WasteKind.general` 的，取前 `NEARBY_LIMIT`
4. 一個都沒有 → `message = f"附近 {radius_m} 公尺內那天沒有收一般垃圾的點。"`
5. `arrivals = eta_service.day_arrivals(session, ids, day, at)`；組 `stops`（`model_dump(mode="json")`）

- [ ] **Step 1: 寫失敗的測試**（加在 `backend/tests/agent/test_tools.py`；`MONDAY` = 2026-12-07 18:00）

```python
@pytest.mark.parametrize("bad", ["2026/12/08", "2026-2-3", "20261208", "2026-02-30", "明天", ""])
def test_parse_day_rejects(bad):
    with pytest.raises(ToolError, match="可查 2026-10-05 到 2026-12-14"):
        parse_day(bad, MONDAY)

def test_parse_day_range_edges():
    assert parse_day("2026-10-05", MONDAY) == date(2026, 10, 5)
    assert parse_day("2026-12-14", MONDAY) == date(2026, 12, 14)
    for bad in ("2026-10-04", "2026-12-15"):
        with pytest.raises(ToolError, match="可查"):
            parse_day(bad, MONDAY)

def test_run_tool_day_schedule_past_actual(db_session, add_stop, add_arrival):
    sid = add_stop(1, slots=EVENING)
    add_arrival(sid, date(2026, 11, 30), datetime(2026, 11, 30, 19, 4, tzinfo=TAIPEI))
    out = run_tool(db_session, "day_schedule", {"date": "2026-11-30"}, *USER, MONDAY)
    assert (out["date"], out["weekday"], out["relation"], out["message"]) == ("2026-11-30", 1, "past", None)
    assert out["stops"][0]["arrival"]["source"] == "actual"

def test_run_tool_day_schedule_skips_stops_without_slot_that_day(db_session, add_stop):
    add_stop(1, dlat=0.0001, slots=[(2, "general", time(19, 0), time(19, 0))])  # Tuesday only, nearest
    far = add_stop(2, dlat=0.002, slots=EVENING)
    out = run_tool(db_session, "day_schedule", {"date": "2026-11-30"}, *USER, MONDAY)
    assert [s["stop"]["id"] for s in out["stops"]] == [far]

def test_run_tool_day_schedule_limits_to_10(db_session, add_stop): ...   # 12 Monday stops -> 10

def test_run_tool_day_schedule_holiday(db_session, add_stop):
    add_stop(1, slots=[(5, "general", time(19, 0), time(19, 0))])  # 2026-12-25 is Friday
    out = run_tool(db_session, "day_schedule", {"date": "2026-12-25"}, *USER,
                   datetime(2026, 12, 20, 12, 0, tzinfo=TAIPEI))
    assert out["stops"] == [] and "國定假日" in out["message"]

def test_run_tool_day_schedule_no_stops_message(db_session): ...  # -> "附近 500 公尺內那天沒有收一般垃圾的點。"
```

`test_run_tool_rejects_bad_input` 的參數表加上：`("day_schedule", {})`、`("day_schedule", {"date": 20261208})`、`("day_schedule", {"date": "2026-12-08", "radius_m": 5000})`、`("day_schedule", {"date": "2026-12-08", "at": "x"})`。

`test_tools_have_no_location_inputs` 的名稱集合改成 `{"recommend_stops", "nearby_stops", "day_schedule"}`。

`backend/tests/agent/test_service.py` 加：

```python
def test_system_prompt_explains_day_schedule():
    for word in ("day_schedule", "推測", "seen", "none"):
        assert word in SYSTEM_PROMPT
```

- [ ] **Step 2: 跑測試，確認失敗**

Run: `pytest tests/agent -q`
Expected: FAIL（`ImportError: cannot import name 'parse_day'`）

- [ ] **Step 3: 實作工具與系統提示**

工具說明（description）要寫清楚：查今天以外的日子，或「今天已經來過了嗎」時用；日期用訊息開頭的「現在時間」換算。系統提示照 spec §5 的四點加上去。確切字句由實作者決定。

- [ ] **Step 4: 跑測試，確認通過**

Run: `pytest -q`
Expected: 全部 PASS（含原有 chat、recommendation、eta 測試）

- [ ] **Step 5: Commit**

```bash
git add backend/app/modules/agent/tools.py backend/app/modules/agent/service.py backend/tests/agent/test_tools.py backend/tests/agent/test_service.py
git commit -m "feat(chat): add day_schedule tool for past and future days"
```

---

### Task 3: 文件同步

**Files:**
- Modify: `docs/specs/2026-12-17-chat-day-schedule-design.md`（狀態改成 `Implemented / Unverified`；檔尾加「實作結果」段）
- Modify: `docs/specs/2026-12-08-chat-design.md` §5（表格加第 3 列，指向新 spec）
- Modify: `docs/architecture/api-reference.md:320-322`（`tool` 加 `day_schedule`；`result` 加格式說明）
- Modify: `DESIGN.md:374`（LLM Agent 列：工具改成 3 個，附新 spec）

- [ ] **Step 1: 改上面 4 個文件**。狀態寫 `Implemented / Unverified`：只有 Mock Claude 測試，真的 Claude 會不會選對工具、算對日期還沒驗證。

- [ ] **Step 2: 檢查文件跟程式一致**

Run: `git diff --stat main` 
Expected: 只有本計畫列出的檔案

- [ ] **Step 3: Commit**

`DESIGN.md` 開工前就有別人未提交的改動，不能整檔 stage，也不能用互動式 `git add -p`。做法：從 `git diff DESIGN.md` 取出**只含 LLM Agent 那一列**的 hunk，存成暫存 patch（放 repo 外），再 `git apply --cached <patch>`。最後用 `git diff --cached DESIGN.md` 確認只有那一列。

```bash
git add docs/specs/2026-12-17-chat-day-schedule-design.md docs/specs/2026-12-08-chat-design.md docs/architecture/api-reference.md
git apply --cached <只含 LLM Agent 列的 patch>
git diff --cached DESIGN.md   # 只能看到 LLM Agent 那一列
git commit -m "docs: document day_schedule chat tool"
```
