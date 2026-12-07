# ETA Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 從 GPS 偵測「車到點」，用表定／歷史／今天遲到修正三種方法估 ETA，讓 `GET /stops/{id}/eta` 回真資料，並用測試段算出 MAE、RMSE。

**Architecture:** 新模組 `backend/app/modules/eta/`：`arrivals.py`（GPS 兩筆之間內插 → `stop_arrivals`）、`baseline.py`（表定與歷史的平常時間）、`service.py`（狀態判斷＋今天遲到修正，對外只開 `estimate_many`／`estimate`）、`evaluate.py`（評分指令）。API 只呼叫 `service.py`。

**Tech Stack:** Python 3.12、FastAPI、SQLAlchemy 2（`text()` SQL，照 `gis/service.py` 寫法）、PostgreSQL + PostGIS、Alembic、pytest。

**Spec:** `docs/specs/2026-12-07-eta-design.md`（每個 Task 開工前都要讀對應段落）

**跑測試：** 在 `backend/` 下執行 `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`（下面簡寫 `PY -m pytest`）。開工前 81 passed。DB 測試要 Docker 的 `db` 在跑（`docker compose up -d`）。

## Global Constraints

- 模組函式一律把 `at`（臺北時間 aware datetime）當參數傳入，**不讀系統時鐘**（`backend-architecture.md` §6）。
- 不偷看未來：歷史到點 `service_date < at 的日期`（評分再加 `< 2026-11-07`）；今天的到點 `evidence_at ≤ at`；GPS `observed_at ≤ at`。
- 只管一般垃圾（`kind = 'general'`）；資源回收不估。
- 只處理有座標、`geocode_level <> 'suspect'` 的點（同 `gis/service.py` 的 `VISIBLE`）；其他 → API 404 `stop_not_found`。
- 國定假日（`Settings.national_holidays`）→ `no_data`，也不偵測到點。
- `day_index` 轉星期用 `Settings.schedule_day_index_to_iso_weekday`。
- Log 不記座標（`AGENTS.md` §9.4）。
- 設定值（全部放 `backend/app/core/config.py` 的 `Settings`，有預設值）：`arrival_radius_m=100`、`arrival_window_before_min=60`、`arrival_window_after_min=90`、`max_ping_gap_min=15`、`live_gps_max_age_min=15`、`history_min_records=3`、`history_weeks=8`、`schedule_offset_low_min=-13`、`schedule_offset_high_min=25`、`delay_max_records=3`、`delay_window_min=60`。
- 評分不能用測試段調參數；門檻固定 100 m。
- Commit message 英文、Conventional Commits，結尾加 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。

## Review Focus

1. **跨午夜的時段**（例如表定 23:40，車 00:10 才到）：到點的 `service_date` 要是表定那天，不是隔天 → Task 1 測試 `test_late_night_slot_keeps_service_date`。
2. **收運點沒車牌**（`car_licence IS NULL`，6 點）：沒有到點、沒有 live，ETA 照樣用歷史或表定，不能出錯 → Task 3 測試 `test_stop_without_car_licence_uses_schedule`。
3. **只有一筆 GPS 靠近、前後 15 分鐘內沒有其他筆**：仍算到點（零長度段），時間就是那筆 → Task 1 測試 `test_lone_ping_counts_as_arrival`。
4. **今天遲到修正用到的別的點沒有歷史**：那個點的 baseline 要退回表定，不能跳過或出錯 → Task 4 測試 `test_delay_uses_schedule_baseline_for_stops_without_history`。
5. **`at` 在今天第一筆 GPS 之前**（例如早上查晚上的點）：不是 `stale`，照歷史／表定 → Task 3 測試 `test_no_gps_today_is_not_stale`。

---

### Task 1: 到點偵測（D1）

**Files:**
- Create: `backend/app/db/migrations/versions/0002_stop_arrivals_evidence.py`
- Modify: `backend/app/db/models.py`（`StopArrival` 加 `evidence_at`）
- Modify: `backend/app/core/config.py`（加 Global Constraints 列的全部 ETA 設定）
- Create: `backend/app/modules/eta/__init__.py`、`backend/app/modules/eta/arrivals.py`
- Move: `backend/tests/gis/conftest.py` 的 `add_stop`、`USER`、`MONDAY` → `backend/tests/conftest.py`；`tests/gis/test_nearby.py` 改成 `from tests.conftest import MONDAY, USER`；刪掉 `tests/gis/conftest.py`
- Modify: `backend/tests/conftest.py`（再加 `add_ping` fixture）
- Test: `backend/tests/eta/test_arrivals.py`、`backend/tests/db/test_schema.py`

**Interfaces:**
- Produces:
  - `stop_arrivals.evidence_at timestamptz NOT NULL`
  - `detect_arrivals(session: Session, start: date, end: date, radius_m: float | None = None, write: bool = True) -> int`：處理 `start`～`end`（含）每一天，回傳偵測到的到點數；`write=False` 只算不寫（給敏感度分析用）；`radius_m=None` 用設定值。
  - CLI：`python -m app.modules.eta.arrivals --from YYYY-MM-DD --to YYYY-MM-DD [--radius-m N] [--dry-run]`，印出筆數。
  - 測試 fixture `add_ping(car: str, dlat: float, at: datetime) -> None`：在 `USER` 北方 `dlat` 度插一筆 `vehicle_observations`（`source='historical'`、`raw='{}'`、`collected_at=at`）。
  - 測試 fixture `add_stop(...)`：同現有簽名（`source_index, dlat=0.001, level, source, slots, with_geom, car_licence`）。

- [ ] **Step 1: 搬 `add_stop` 到 `tests/conftest.py`，加 `add_ping`，跑 `PY -m pytest -q`**
  Expected: 81 passed（只是搬家）。

- [ ] **Step 2: 寫失敗測試** `tests/db/test_schema.py::test_stop_arrivals_has_evidence_at`（`inspect` 欄位有 `evidence_at`）與 `tests/eta/test_arrivals.py`。共用情境：`add_stop(1, dlat=0, slots=[(1, "general", time(19, 0), time(19, 0))])`（星期一 19:00），車牌 `KED-0001`，日期 `2026-10-05`（星期一）。

```python
def test_interpolates_between_pings(db_session, add_stop, add_ping):
    # pings 222 m south at 19:00 and 222 m north at 19:10 -> passes the stop at 19:05
    add_ping("KED-0001", -0.002, T(19, 0)); add_ping("KED-0001", 0.002, T(19, 10))
    assert detect_arrivals(db_session, MON, MON) == 1
    row = arrival_row(db_session)  # (arrived_at, evidence_at, method, service_date)
    assert abs(row.arrived_at - T(19, 5)) < timedelta(seconds=30)
    assert row.evidence_at == T(19, 10) and row.method == "interpolated" and row.service_date == MON

def test_far_segment_is_not_arrival(...):        # both pings ~200 m east of the stop (dlon=0.002) -> 0 rows
def test_gap_over_15_min_is_not_linked(...):     # -0.002 at 19:00, +0.002 at 19:20 -> 0 rows
def test_lone_ping_counts_as_arrival(...):       # one ping at dlat=0.0005 (~55 m) at 19:03, nothing else -> arrived_at == evidence_at == 19:03
def test_other_car_is_ignored(...):              # pings from "XXX-9999" -> 0 rows
def test_outside_window_is_ignored(...):         # pass at 17:30 (before 19:00 - 60 min) -> 0 rows
def test_late_night_slot_keeps_service_date(...):# slot 23:40 Monday, pass at 00:10 Tuesday -> service_date == MON
def test_suspect_unlocated_and_holiday_skipped(...): # suspect stop / no geom / date 2026-10-10 (Sat holiday, slot day_index 6) -> 0 rows
def test_rerun_overwrites(...):                  # run twice -> still 1 row
def test_dry_run_writes_nothing(...):            # write=False returns 1, table empty
def test_radius_param(...):                      # ping 0.0012 deg (~133 m) only: default 0 rows, radius_m=150 -> 1
```

`add_ping` 的 `dlat` 是往北；「遠的段」用經度偏移，請在 `add_ping` 加 `dlon: float = 0` 參數。

- [ ] **Step 3: 跑 `PY -m pytest tests/eta tests/db -q`**，Expected: FAIL（`evidence_at` 不存在／`detect_arrivals` 不存在）。

- [ ] **Step 4: 實作 migration、model、設定、`detect_arrivals`、CLI**
  - Migration `0002`：`add_column("stop_arrivals", evidence_at timestamptz NOT NULL)`（表是空的，不用 default），downgrade 刪欄位。
  - 演算法（spec §4.1），建議一支 SQL 一天跑一次：
    1. 候選＝可見的點 × 當天星期對應的 `day_index` 的 `general` 時段；窗＝`(day + start_time) - 60 min` ～ `(day + end_time) + 90 min`（臺北時間）。
    2. 取 `car = car_licence` 且 `observed_at` 在窗內的 GPS，依時間排序，用 `LEAD` 配成相鄰兩筆；相隔 > `max_ping_gap_min` 的不配。每筆 GPS 本身也當一個零長度段（`evidence_at = observed_at`）。
    3. 在 EPSG:3826 算點到每段距離（`ST_Distance`）與投影比例（`ST_LineLocatePoint`）；取距離最小的段，≤ `radius_m` 才算。
    4. `arrived_at = t1 + frac * (t2 - t1)`，`evidence_at = t2`；`INSERT ... ON CONFLICT (stop_id, car, service_date) DO UPDATE`。

- [ ] **Step 5: 跑 `PY -m pytest -q`**，Expected: 全部 PASS（81 + 新的）。

- [ ] **Step 6: Commit** `feat(eta): detect stop arrivals from GPS pings`

### Task 2: 平常時間（baseline）

**Files:**
- Create: `backend/app/modules/eta/baseline.py`
- Test: `backend/tests/eta/test_baseline.py`

**Interfaces:**
- Consumes: Task 1 的 `stop_arrivals`、設定值。
- Produces:
  - `@dataclass(frozen=True) class Baseline: eta: datetime; low: datetime; high: datetime; method: str`（`method` 是 `"schedule"` 或 `"historical_avg"`）
  - `schedule_baseline(day: date, start: time, end: time) -> Baseline`：`eta` = 時段中點，`low` = start + `schedule_offset_low_min`，`high` = end + `schedule_offset_high_min`，都在 `day` 的臺北時間。
  - `historical_baselines(session: Session, stop_ids: list[int], day: date, before: date) -> dict[int, Baseline]`：同一個 ISO 星期、`before - history_weeks 週 ≤ service_date < before` 的到點；筆數 ≥ `history_min_records` 才有；`eta` = 到點「時刻」平均（換成秒平均再接回 `day`），`low`/`high` = 最早／最晚時刻。時刻用臺北時間；跨午夜的到點（00:xx 屬於前一天的時段）時刻要 +24 小時再平均。

- [ ] **Step 1: 寫失敗測試**（下面的 18:47、19:25 是預設偏差 −13／+25 的結果。Task 6 會改偏差，所以測試的期望值要用 `get_settings().schedule_offset_low_min`／`high_min` 算，不要寫死。Task 3、4 的測試也一樣）

```python
def test_schedule_baseline_widens_point_slot():
    b = schedule_baseline(MON, time(19, 0), time(19, 0))
    assert (b.eta, b.low, b.high, b.method) == (T(19, 0), T(18, 47), T(19, 25), "schedule")

def test_history_needs_three_records(...):        # 2 past Mondays -> {} ; 3 -> has stop
def test_history_mean_min_max(...):               # arrivals 19:00, 19:10, 19:20 on 3 past Mondays -> eta 19:10, low 19:00, high 19:20, method historical_avg
def test_history_ignores_other_weekdays_and_future(...):  # a Tuesday arrival and one with service_date >= before are excluded
def test_history_only_last_8_weeks(...):          # an arrival 9 weeks before is excluded
def test_history_across_midnight(...):            # 23:50, 00:10 (next calendar day, same service_date), 00:00 -> eta 00:00 of day+1
```

- [ ] **Step 2: 跑 `PY -m pytest tests/eta/test_baseline.py -q`**，Expected: FAIL（import error）。
- [ ] **Step 3: 實作 `baseline.py`**（歷史用一支 SQL：`stop_id = ANY(:ids)`、`EXTRACT(ISODOW FROM service_date)`，時刻＝`arrived_at - service_date 的 00:00`，單位秒，所以跨午夜自然 > 86400）。
- [ ] **Step 4: 跑 `PY -m pytest -q`**，Expected: 全部 PASS。
- [ ] **Step 5: Commit** `feat(eta): add schedule and historical baselines`

### Task 3: `estimate_many` 狀態判斷（不含 live）

**Files:**
- Create: `backend/app/modules/eta/service.py`
- Test: `backend/tests/eta/test_service.py`
- Modify: `docs/architecture/backend-architecture.md` §4（`passed` 規則改成 spec §3.3 B；`distance_speed` → `delay_shift`；§5 `stop_arrivals` 加 `evidence_at`；§7.3 降級表同步）

**Interfaces:**
- Consumes: Task 2 的 `Baseline`、`schedule_baseline`、`historical_baselines`；`app.api.schemas.EtaEstimate`、`EtaStatus`。
- Produces:
  - `estimate_many(session: Session, stop_ids: list[int], at: datetime, history_before: date | None = None, use_history: bool = True, use_live: bool = True) -> dict[int, EtaEstimate]`：只含可見的點（不可見、不存在的 id 不在結果裡）。`history_before=None` 表示用 `at.date()`；有給就用 `min(at.date(), history_before)`。
  - `estimate(session: Session, stop_id: int, at: datetime) -> EtaEstimate | None`

狀態順序照 spec §4.4（第 3 列 live 在 Task 4 才做，這個 Task 先當作 live 永遠算不出來）。`data_time`：`stale` 填今天（臺北 00:00 起）`≤ at` 的最後一筆 GPS 時間；其他填 `None`。`scheduled_start/end`：除了 `no_data` 都填當天表定。

- [ ] **Step 1: 寫失敗測試**（`at` 都在 `MON` 的臺北時間）

```python
def test_no_general_slot_today_is_no_data(...)          # only a Tuesday slot -> status no_data, eta None, scheduled_start None
def test_holiday_is_no_data(...)                        # 2026-10-10 slot day_index 6 -> no_data
def test_schedule_only(...)                             # at 18:00, no history -> schedule_only, eta 19:00, low 18:47, high 19:25, method schedule
def test_historical(...)                                # 3 past Monday arrivals 19:00/19:10/19:20 -> historical, eta 19:10, method historical_avg
def test_use_history_false_forces_schedule(...)         # same data, use_history=False -> schedule_only
def test_history_before_cuts_history(...)               # history_before = date of 2nd record -> only 1 record -> schedule_only
def test_passed_by_arrival_record(...)                  # today's arrival evidence_at 18:50, at 19:00 -> passed, eta None, scheduled_start filled
def test_arrival_with_future_evidence_is_ignored(...)   # today's arrival evidence_at 19:10, at 19:05 -> not passed
def test_passed_after_eta_high(...)                     # schedule only, at 19:26 -> passed
def test_stale(...)                                     # car ping today at 17:00, at 18:00 -> stale, data_time 17:00, method schedule
def test_no_gps_today_is_not_stale(...)                 # car ping yesterday only -> schedule_only
def test_stop_without_car_licence_uses_schedule(...)    # add_stop(car_licence=None) -> schedule_only, no error
def test_hidden_and_unknown_stops_are_absent(...)       # suspect / no geom / 999999999 -> not in dict; estimate() -> None
```

- [ ] **Step 2: 跑 `PY -m pytest tests/eta/test_service.py -q`**，Expected: FAIL。
- [ ] **Step 3: 實作 `service.py`**：一次查出全部點的可見性＋今天的 general 時段＋車牌、今天的到點（`evidence_at ≤ at`）、每台車今天 `≤ at` 的最後 GPS 時間；再呼叫 `historical_baselines` 一次。逐點照 §4.4 判斷。
- [ ] **Step 4: 跑 `PY -m pytest -q`**，Expected: 全部 PASS。
- [ ] **Step 5: 改 `backend-architecture.md`**（見 Files）。
- [ ] **Step 6: Commit** `feat(eta): estimate status from arrivals, history and schedule`

### Task 4: 今天遲到修正（live）

**Files:**
- Modify: `backend/app/modules/eta/service.py`
- Test: `backend/tests/eta/test_service.py`

**Interfaces:**
- Consumes: Task 3 的 `estimate_many` 內部查到的資料。
- Produces: `estimate_many` 的 spec §4.4 第 3 列：`status = live`、`method = "delay_shift"`、`data_time` = 車 `≤ at` 的最新 GPS 時間。

規則（spec §4.3）：車在 `[at - live_gps_max_age_min, at]` 有 GPS；取這台車今天 `evidence_at ≤ at` 且 `arrived_at ≥ at - delay_window_min` 的到點，最新的 `delay_max_records` 筆；每筆遲到 = `arrived_at - 那個點的 baseline.eta`（baseline 照同樣的 `use_history`／`history_before` 規則，沒歷史就用表定）；今天遲到 = 中位數；這個點的 `eta/low/high` = baseline 各自加遲到。`at > 平移後的 high` → `passed`。`use_live=False` 時整段跳過。

- [ ] **Step 1: 寫失敗測試**。情境：點 A、B 同車 `KED-0001`，A 表定 18:40，B 表定 19:00；A 今天 18:50 到（`evidence_at` 18:52）；車 18:55 有 GPS；`at` = 18:56。

```python
def test_live_shifts_by_todays_delay(...)       # B: live, method delay_shift, eta 19:10, low 18:57, high 19:35, data_time 18:55
def test_live_needs_fresh_gps(...)              # last ping 18:30 -> B is stale, not live
def test_live_needs_an_arrival_today(...)       # no A arrival -> B falls back (schedule_only)
def test_use_live_false(...)                    # use_live=False -> B schedule_only
def test_delay_uses_schedule_baseline_for_stops_without_history(...)  # B has 3 history records, A has none -> delay computed against A's schedule eta
def test_live_passed_after_shifted_high(...)    # A delay +10, at 19:36 with fresh GPS at 19:35 -> B passed
def test_delay_is_median_of_last_three(...)     # 4 arrivals today with delays +2,+4,+20,+6 (oldest first) -> uses last 3 (+4,+20,+6) -> +6
```

- [ ] **Step 2: 跑 `PY -m pytest tests/eta/test_service.py -q`**，Expected: 新測試 FAIL。
- [ ] **Step 3: 實作**。
- [ ] **Step 4: 跑 `PY -m pytest -q`**，Expected: 全部 PASS。
- [ ] **Step 5: Commit** `feat(eta): shift live estimates by today's delay`

### Task 5: `GET /stops/{id}/eta` 換成真資料

**Files:**
- Modify: `backend/app/api/stops.py`（`stop_eta` 改呼叫 `eta.estimate(session, stop_id, resolve_at(at))`，`None` → 404 `stop_not_found`；刪掉 `_require_stop`）
- Modify: `backend/tests/api/test_contract.py`（`test_stop_eta_shape` 改用 `client_with_db` + `add_stop`）
- Test: `backend/tests/eta/test_api.py`
- Modify: `docs/architecture/api-reference.md`（一分鐘表該列 ✅；§2.4 加規則表：狀態順序、`delay_shift`、表定範圍加寬、`stale` 的 `data_time`、404；§3.2 `passed` 說明改成「有到點紀錄或超過 `eta_high`」）

**Interfaces:**
- Consumes: Task 3/4 的 `estimate`。
- Produces: 無新介面。`fixtures.stop_eta` 留著（`/recommendations` 假資料還在用）。

- [ ] **Step 1: 寫失敗測試** `tests/eta/test_api.py`：

```python
def test_eta_endpoint_schedule_only(client_with_db, add_stop):
    sid = add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])
    r = client_with_db.get(f"/stops/{sid}/eta", params={"at": "2026-10-05T18:00:00"})
    assert r.status_code == 200
    assert r.json()["status"] == "schedule_only" and r.json()["eta"] == "2026-10-05T19:00:00+08:00"

def test_eta_endpoint_hidden_stop_404(...)   # suspect -> 404 stop_not_found
```

- [ ] **Step 2: 跑**，Expected: FAIL（還在回假資料）。
- [ ] **Step 3: 實作**，改 contract 測試。
- [ ] **Step 4: 跑 `PY -m pytest -q`**，Expected: 全部 PASS。
- [ ] **Step 5: 改 `api-reference.md`**。
- [ ] **Step 6: Commit** `feat(eta): serve real estimates from /stops/{id}/eta`

### Task 6: 回補到點＋用開發段校正（真資料）

**Files:**
- Create: `docs/research/eta-arrivals.md`
- Modify: `backend/app/core/config.py`（`schedule_offset_low_min`／`high_min` 改成實測值）

**Interfaces:**
- Consumes: Task 1 的 CLI。
- Produces: 本機 DB 的 `stop_arrivals` 有 2026-10-05～2026-11-19 的資料；新的表定偏差值。

- [ ] **Step 1: 敏感度（只看開發段）**：`--from 2026-10-05 --to 2026-11-06 --dry-run` 分別跑 `--radius-m 50`、`100`、`150`，記下筆數，並算覆蓋率＝筆數 ÷ 開發段「可見點 × 有一般時段的天數」（排除假日）。
- [ ] **Step 2: 回補**：`python -m app.modules.eta.arrivals --from 2026-10-05 --to 2026-11-19`。記下總筆數與執行時間。
- [ ] **Step 3: 算表定偏差**：只用 `service_date < 2026-11-07` 的到點，算（實際到點 − 表定開始）的 P10、P90（分鐘），四捨五入成整數寫進 `config.py`。**不要看測試段。**
- [ ] **Step 4: 寫 `docs/research/eta-arrivals.md`**：日期、指令、50/100/150 m 的筆數與覆蓋率、P10/P90、每個星期幾平均有幾筆歷史的點比例（≥3 筆）、限制（答案是偵測出來的、開發段每 10 分鐘一筆）。
- [ ] **Step 5: 跑 `PY -m pytest -q`**，Expected: 全部 PASS（測試的期望偏差是讀設定算的，改值不會壞）。
- [ ] **Step 6: Commit** `chore(eta): calibrate schedule offsets on development data`

### Task 7: 評分（D4）

**Files:**
- Create: `backend/app/modules/eta/evaluate.py`
- Test: `backend/tests/eta/test_evaluate.py`
- Create: `docs/research/eta-evaluation.md`（評分結果）
- Modify: `DESIGN.md`（§6 ETA 方法、§8 評估表 Distance-Speed → 今天遲到修正、§13 ETA Engine 狀態、§14 Change Log）、`docs/plans/2026-11-25-work-items.md`（D1～D4 標完成）

**Interfaces:**
- Consumes: Task 3/4 的 `estimate_many`。
- Produces:
  - `@dataclass class Score: asked: int; answered: int; false_passed: int; mae_min: float | None; rmse_min: float | None; coverage: float | None`
  - `score(pairs: list[tuple[datetime, EtaEstimate]]) -> Score`：`pairs` 是（實際到點, 回答）。`status == passed` 算 `false_passed`、不進 MAE；`eta is None` 的其他狀態不算 answered；`coverage` = 實際落在 `[eta_low, eta_high]` 的比例。
  - CLI：`python -m app.modules.eta.evaluate [--sample N] [--out PATH]`

流程（spec §4.6）：答案＝`service_date ≥ 2026-11-07` 的到點；每筆在到點前 10、30、60 分鐘各問一次；三種設定：`schedule`（`use_history=False, use_live=False`）、`history`（`True, False`）、`full`（`True, True`），全部 `history_before=date(2026, 11, 7)`。輸出每個設定 × 提前時間的 `Score`、三種都有答的共同部分的 MAE/RMSE、`status` 筆數、測試段每天筆數。全部跑超過 30 分鐘就用 `--sample 2000`（固定 seed），報告寫抽樣數。

- [ ] **Step 1: 寫失敗測試** `test_evaluate.py`：

```python
def test_score_mae_rmse_coverage():
    # errors +2 min and -4 min, both inside range -> mae 3, rmse sqrt(10), coverage 1.0
def test_score_counts_false_passed_separately():
    # one passed answer -> false_passed 1, answered 0, mae None
def test_score_ignores_no_eta():
    # schedule_only with eta None never happens; no_data -> not answered
```

- [ ] **Step 2: 跑**，Expected: FAIL。
- [ ] **Step 3: 實作 `score` 與 CLI**。
- [ ] **Step 4: 跑 `PY -m pytest -q`**，Expected: 全部 PASS。
- [ ] **Step 5: 真資料跑一次** `python -m app.modules.eta.evaluate --out ../docs/research/eta-evaluation.md`，確認檔案有三種設定 × 三個提前時間的表，並在檔頭寫日期、指令、限制（答案是偵測出來的；測試段天數；只用一般垃圾）。**只寫跑出來的數字。**
- [ ] **Step 6: 改 `DESIGN.md`、工作表**（ETA Engine → `Implemented / Verified`，附評分檔連結）。
- [ ] **Step 7: Commit** `feat(eta): evaluate ETA methods on the test period`
