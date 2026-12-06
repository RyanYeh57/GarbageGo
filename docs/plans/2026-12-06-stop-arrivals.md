# D1 到點判斷 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 從 `vehicle_observations` 判斷垃圾車實際到點，寫進 `stop_arrivals`；車輛用「車號＋GPS＋路線」混合指派，存進新表 `stop_car_assignments`；停收日用清單＋自動偵測排除。

**Architecture:** 新模組 `app/modules/arrivals/`。純邏輯（幾何、第一次經過、指派規則、停收日判斷）不碰資料庫，用 unit test 做 TDD；資料庫讀寫集中在 `repo.py`，流程串接在 `service.py`，CLI 在 `__main__.py`。「哪些車在時段內經過哪些點」（車輛指派用）用 PostGIS 算（線段 `ST_DWithin`），單一車的「第一次經過時間」用 Python 純函式算。

**Tech Stack:** Python 3.12、SQLAlchemy 2.0、PostGIS、Alembic、pytest（沿用；**不新增依賴**）。

**Spec:** `docs/specs/2026-12-06-stop-arrivals.md`

**Branch:** `feat/stop-arrivals`（從 `origin/main` `eec2c6a` 開）。只 commit 到本機，push 與 PR 由使用者決定。

## 檔案

| 檔案 | 新增／修改 | 責任 |
|---|---|---|
| `backend/app/db/migrations/versions/0002_stop_arrivals_evidence.py` | 新增 | `stop_arrivals` 加 4 欄、建 `stop_car_assignments` |
| `backend/app/db/models.py` | 修改 | 對應 ORM |
| `backend/app/core/config.py` | 修改 | 到點與指派參數（有預設值） |
| `backend/app/modules/arrivals/__init__.py` | 新增 | |
| `backend/app/modules/arrivals/detect.py` | 新增 | 純函式：投影、線段距離、`first_pass()` |
| `backend/app/modules/arrivals/assign.py` | 新增 | 純函式：路線車、`choose_car()` |
| `backend/app/modules/arrivals/calendar.py` | 新增 | 停收日清單讀取、全市到點率低時判停收 |
| `backend/app/modules/arrivals/no_street_collection_days.csv` | 新增 | 已知停收日（日期、原因、來源） |
| `backend/app/modules/arrivals/repo.py` | 新增 | SQL：讀時段、軌跡、經過統計；寫指派、寫到點 |
| `backend/app/modules/arrivals/service.py` | 新增 | `assign_week()`、`detect_day()` |
| `backend/app/modules/arrivals/__main__.py` | 新增 | CLI：`assign`、`detect` |
| `backend/tests/arrivals/test_detect.py` 等 | 新增 | 見各 Task |
| `backend/tests/db/test_schema.py` | 修改 | 新欄位、新表 |
| `DESIGN.md`、`docs/architecture/backend-architecture.md` §5 | 修改 | 文件同步（已在規格 commit 先改） |

## 參數（`Settings`，預設值）

| 名稱 | 值 |
|---|---|
| `arrival_radius_m` | 100 |
| `arrival_window_min` | 60 |
| `arrival_max_gap_min` | 16 |
| `arrival_pass_sep_min` | 10 |
| `assign_history_days` | 28 |
| `assign_plate_share_min` | 0.5 |
| `no_collection_rate_max` | 0.10 |

---

### Task 1：migration 0002 與 models

**Files:** `0002_stop_arrivals_evidence.py`、`models.py`、`tests/db/test_schema.py`

- [x] 在 `test_schema.py` 加測試：`stop_arrivals` 有 `evidence_at`、`min_dist_m`、`n_passes`、`car_source`；`stop_car_assignments` 存在，欄位如規格 §6.2，唯一鍵 (`stop_id`, `weekday`, `valid_from`)。
- [x] 跑 `pytest tests/db -q`，確認失敗。
- [x] 寫 migration（`revision = "0002"`, `down_revision = "0001"`）。既有 `stop_arrivals` 是空表（D1 之前沒有寫入程式），新欄位直接 `nullable=False`；`downgrade()` 刪表、刪欄。
- [x] 更新 `models.py`（`StopArrival` 加 4 欄、新增 `StopCarAssignment`）。
- [x] 跑 `pytest -q` 全部通過。
- [x] Commit：`feat(db): add arrival evidence columns and stop_car_assignments`

### Task 2：第一次經過（純函式）

**Files:** `arrivals/detect.py`、`tests/arrivals/test_detect.py`

介面：

```python
@dataclass(frozen=True)
class Fix:            # one GPS fix of one car, already projected to metres
    t: float          # observed_at, epoch seconds
    x: float
    y: float
    known_at: float   # collected_at, epoch seconds

@dataclass(frozen=True)
class Pass:
    arrived_at: float
    evidence_at: float
    min_dist_m: float
    n_passes: int
    method: str       # "gps_point" | "gps_segment"

def to_xy(lon: float, lat: float, lat0: float = 24.15) -> tuple[float, float]: ...
def first_pass(fixes: Sequence[Fix], stop_xy: tuple[float, float], window: tuple[float, float],
               radius_m: float, max_gap_s: float, pass_sep_s: float) -> Pass | None: ...
```

- [x] 寫測試（每個一個 case）：
  - 一個 GPS 點就在 30 m 內 → `method="gps_point"`、`arrived_at` = 該點時間、`evidence_at` = 該點 `known_at`。
  - 兩點都在 300 m 外、直線穿過收運點 → `gps_segment`，`arrived_at` 是線段**進入** 100 m 的內插時間（不是最近點時間），`evidence_at` = 終點 `known_at`。
  - 兩點相隔 20 分（> 16 分）→ 不連線，回 `None`。
  - 經過兩次（中間離開 100 m 超過 10 分）→ 取第一次、`n_passes=2`；`min_dist_m` 是兩次中較近的距離。
  - 進入 100 m 的時間在時間窗外 → 不算。
  - 窗內沒進入 100 m → `None`。
  - 空輸入 → `None`。
- [x] 跑測試確認失敗 → 實作 → 跑測試通過。
- [x] Commit：`feat(arrivals): first-pass arrival detection`

### Task 3：車輛指派規則（純函式）

**Files:** `arrivals/assign.py`、`tests/arrivals/test_assign.py`

介面：

```python
def route_trucks(stop_days: Mapping[tuple[str, int, str], int]) -> dict[tuple[str, int], str]:
    """(plate, weekday, car) -> stop-days seen  =>  (plate, weekday) -> car with most stop-days (tie: smaller car id)."""

@dataclass(frozen=True)
class Assignment:
    car: str
    car_source: str   # "plate" | "route"
    evidence_days: int

def choose_car(plate: str, route_car: str | None, plate_days: int, route_days: int,
               window_days: int, share_min: float) -> Assignment: ...
```

- [x] 寫測試：
  - 車號的車出現 3/5（≥ 0.5）→ 用車號。
  - 車號 0/5、路線車 4/5 → 用路線車。
  - 車號 1/5、路線車 1/5（沒有更多）→ 仍用車號（不放棄）。
  - `window_days = 0`（沒有歷史）→ 用車號、`evidence_days=0`。
  - `route_car` 為 `None` → 用車號。
  - `route_trucks` 取最多、平手取車號字串較小者（結果可重現）。
- [x] 失敗 → 實作 → 通過 → Commit：`feat(arrivals): hybrid plate/route truck assignment`

### Task 4：停收日

**Files:** `arrivals/calendar.py`、`arrivals/no_street_collection_days.csv`、`tests/arrivals/test_calendar.py`

- [x] CSV 欄位 `date,reason,source`，初始 14 列（規格 §5）。
- [x] 介面：`load_no_collection_days(path=None) -> dict[date, str]`；`is_low_collection_day(n_slots: int, n_arrivals: int, rate_max: float, min_slots: int = 1000) -> bool`。
- [x] 測試：讀到 14 天（含 10-10、10-23、10-24、11-28）；欄位缺漏或日期格式錯 → `ValueError`；到點率 0.05 且時段 5000 → True；時段 < 1000（資料太少，不判）→ False。
- [x] 失敗 → 實作 → 通過 → Commit：`feat(arrivals): no-street-collection day list and low-rate check`

### Task 5：資料庫讀寫與流程（整合測試）

**Files:** `arrivals/repo.py`、`arrivals/service.py`、`tests/arrivals/test_service.py`（用 `db_session` fixture，沒有 `TEST_DATABASE_URL` 會跳過）

`repo.py` 函式：
- `slots_for_date(session, d) -> list[Slot]`：`collection_schedules` `kind='general'`、`day_index` 依設定轉成 `d` 的星期幾、`collection_stops.geom` 不為空且 `geocode_level <> 'suspect'`；回 `stop_id, plate, lon, lat, start, end`。
- `fixes_for_car_day(session, car, d) -> list[Fix]`：當天（臺北時間）該車 GPS，依 `observed_at` 排序。
- `stop_days_seen(session, start, end) -> rows (stop_id, weekday, car, days)`：PostGIS。每車每天相鄰兩點（相隔 ≤ 16 分）組成線段，與有時段的收運點 `ST_DWithin(geography, 100)`，且線段時間與該點時間窗重疊；以 (點, 星期幾, 車) 計數不同日期。停收日由呼叫端排除。
- `assignment_for(session, stop_id, weekday, d) -> (car, car_source) | None`：`valid_from ≤ d` 最新一筆。
- `replace_assignments(session, valid_from, rows)`、`replace_arrivals(session, d, rows)`：先刪後寫。

`service.py`：
- `assign_week(session, monday, settings) -> AssignReport`：用 `monday - 28 天`～`monday - 1 天`（排除停收日）算 `plate_days`、`route_days`、`window_days`，呼叫 Task 3，寫入。
- `detect_day(session, d, settings) -> DetectReport`：停收日清單上 → 不寫、回報原因。否則每個時段用指派的車（沒有指派 → 車號，`car_source='plate'`）跑 `first_pass`；全市到點率 < 10% → 不寫、回報「疑似停收，請確認後加進清單」；否則 `replace_arrivals`。

- [x] 測試資料：2 個收運點、同一車號 `P`、週二 19:00–19:10；車 `P` 的 GPS 從不靠近；車 `R` 每週二都直線穿過兩點。
  - `assign_week` 之後兩點都指派 `R`、`car_source='route'`。
  - `detect_day` 寫入 2 筆到點，`car='R'`，`evidence_at` 等於穿越線段終點那筆的 `collected_at`。
  - 同一天跑兩次結果相同（先刪後寫）。
  - 清單上的停收日 → 0 筆，回報原因。
  - `assignment_for` 不會取到 `valid_from > d` 的指派。
- [x] 失敗 → 實作 → 通過 → Commit：`feat(arrivals): assignment and detection pipeline`

### Task 6：CLI 與真實資料試跑

**Files:** `arrivals/__main__.py`、`tests/arrivals/test_cli.py`

- [x] CLI：`assign --from --to`、`detect --from --to`、`detect --today`；參數錯 → 回 2 並印用法（比照 `ingestion/gps.py`）。測試只測參數解析與用法輸出。
- [x] 本機真實資料試跑（`HOST_DATABASE_URL`，本機 5433）：`assign` 10-05～12-05、`detect` 同期間。記下每天到點率、停收日偵測結果、耗時。**這是試跑紀錄，不是 ETA 評估。**
- [x] 抽查：與 lab v3 的到點（第一次經過、同期間）比對同一 (點, 日) 的 `arrived_at` 差異分布；差異大的抽幾筆看原因並記錄。
- [x] 全部測試 `pytest -q` 通過。
- [x] Commit：`feat(arrivals): CLI for assignment and arrival detection`

### Task 7：文件與完成回報

- [x] `DESIGN.md`：D1 狀態改 `Implemented / Unverified`（試跑數字附來源）。
- [x] `docs/architecture/backend-architecture.md` §5：確認與實作一致。
- [x] `docs/plans/2026-11-25-work-items.md` D1：不改負責人欄（由架構師填），只在 PR 說明寫進度。
- [x] 完成回報（`AGENTS.md` §10）：Changes／Tests／Documentation／Limitations／Next Steps。
- [x] Commit：`docs: sync DESIGN and architecture for stop arrivals`

## 執行紀錄

- 2026-12-06 全部 Task 完成（branch `feat/stop-arrivals`）。偏離計畫之處：停收日清單改為 14 天（規格 §5）；低到點率檢查只算時間窗已結束的時段（規格 §5.2）；Task 6 的 CLI 測試與實作同一步寫成，沒有先單獨跑出失敗；與實驗資料夾的比對用實驗資料夾的 venv（後端不加 pandas）。
