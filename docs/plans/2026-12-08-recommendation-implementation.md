# Recommendation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `POST /recommendations` 回真的推薦：附近的點 → ETA → Valhalla 一次算步行 → slack／可行／排序 → 1 個主推薦 + 最多 2 個備案。

**Architecture:** `gis/valhalla.py` 加 `matrix()`，`gis/service.py` 加 `walk_times()`（失敗降級直線）。新模組 `backend/app/modules/recommendation/service.py`：純函式 `assess`／`rank`／`reason_text` + 串流程的 `recommend()`。API 只呼叫 `recommend()`。`recommendation` 不寫 SQL，只呼叫 `gis`、`eta` 的 service。

**Tech Stack:** Python 3.12、FastAPI、SQLAlchemy 2、httpx、pytest。

**Spec:** `docs/specs/2026-12-08-recommendation-design.md`（每個 Task 開工前讀對應段落）

**跑測試：** 在 `backend/` 下執行 `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`（下面簡寫 `PY -m pytest`）。DB 測試要 Docker 的 `db` 在跑。開工前先跑一次，記下通過數。

**分支：** `feat/recommendations`（從 `feat/stops-nearby` 開出，PR #17 合併後改 base 到 `main`）。

## Global Constraints

- 回應格式 `RecommendationResponse`、`RecommendationItem`、`Risk` **不改**（`backend/app/api/schemas.py`）。
- 函式一律把 `at`（臺北時間 aware datetime）當參數，不讀系統時鐘。
- 只推一般垃圾；`passed`、`no_data` 不推；只回 `feasible = True` 的點。
- `slack_s = eta_low − (at + 步行秒數) − recommend_buffer_s`；`feasible = slack_s ≥ 0 且 (deadline 為空 或 eta ≤ deadline)`。
- 設定（`backend/app/core/config.py` 的 `Settings`）：`recommend_buffer_s: int = 180`、`recommend_max_walk_targets: int = 10`。
- Valhalla 逾時 5 秒（沿用 `valhalla.TIMEOUT_S`）；降級 = 直線 × `DETOUR_FACTOR` ÷ `WALK_SPEED_MPS`，`method = "fallback"`。
- Log 不記座標（`AGENTS.md` §9.4），只記錯誤類型。
- 測試不連外：Valhalla 一律用 `httpx.MockTransport` 或 `monkeypatch.setattr(valhalla, "matrix", ...)`。
- 訊息文字（照抄）：
  - 假日：`今天是國定假日，停止沿街收運，請查環保局國定假日定點班表`
  - 沒有點：`附近 {radius_m} 公尺內今天沒有收一般垃圾的點。`
  - 都不可行：`附近 {radius_m} 公尺內目前沒有確定趕得上的收運點。`
- Commit message 英文、Conventional Commits，結尾加 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。只 add 自己改的檔案；`DESIGN.md` 有別人未 commit 的修改，只 stage 自己的段落。

## Review Focus

1. **Valhalla 回的筆數和送出的點數不一樣**（或格式怪）：整批降級成直線，不能錯位對到別的點 → Task 1 `test_matrix_length_mismatch_raises`。
2. **現在已經過了 `eta_low`，但車還沒來**（還沒到 `eta_high`）：slack 為負 → 不推，訊息說「沒有確定趕得上」，不能 500 → Task 3 `test_recommend_all_infeasible_has_message`。
3. **`deadline` 早於 `at`**：全部不可行，回訊息 → Task 2 `test_assess_deadline_before_eta_is_infeasible`。
4. **國定假日不呼叫 Valhalla**（省外部呼叫，也不送使用者座標）→ Task 3 `test_recommend_holiday_skips_walk`。
5. **只有 1 個可行點**：`alternatives = []`，不把不可行的塞進備案 → Task 3 `test_recommend_single_feasible_has_no_alternatives`。

---

### Task 1: `valhalla.matrix` + `gis.walk_times`

**Files:**
- Modify: `backend/app/modules/gis/valhalla.py`
- Modify: `backend/app/modules/gis/service.py:80-99`
- Test: `backend/tests/gis/test_walk.py`

**Interfaces:**
- Produces:
  - `valhalla.matrix(origin: Point, targets: list[Point], client: httpx.Client | None = None) -> list[tuple[int, int] | None]` — 每個 target 一格 `(duration_s, distance_m)`，走不到是 `None`；整個呼叫失敗 raise `ValhallaError`。
  - `gis.service.walk_times(origin: tuple[float, float], targets: dict[int, tuple[float, float]]) -> dict[int, WalkEstimate]` — key 是收運點 id；`targets` 空就回 `{}` 且不呼叫 Valhalla。

- [ ] **Step 1: 寫失敗的測試**（加在 `tests/gis/test_walk.py`）

```python
MATRIX_OK = {"sources_to_targets": [[
    {"from_index": 0, "to_index": 0, "time": 216.4, "distance": 0.276},
    {"from_index": 0, "to_index": 1, "time": None, "distance": None},
]]}

def test_matrix_asks_pedestrian_and_reads_rows():
    seen = {}
    def handler(request):
        seen["path"], seen["body"] = request.url.path, request.read()
        return httpx.Response(200, json=MATRIX_OK)
    rows = valhalla.matrix(FROM, [TO, TO], client=mock_client(handler))
    assert seen["path"] == "/sources_to_targets"
    assert b'"costing":"pedestrian"' in seen["body"].replace(b" ", b"")
    assert rows == [(216, 276), None]

def test_matrix_length_mismatch_raises():
    with pytest.raises(valhalla.ValhallaError):
        valhalla.matrix(FROM, [TO, TO, TO], client=mock_client(lambda r: httpx.Response(200, json=MATRIX_OK)))

@pytest.mark.parametrize("handler", [  # 同 test_route_failures_raise_valhalla_error 的三種失敗
    lambda r: httpx.Response(400, json={"error_code": 171}),
    lambda r: httpx.Response(200, text="not json"),
    lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow")),
])
def test_matrix_failures_raise_valhalla_error(handler):
    with pytest.raises(valhalla.ValhallaError):
        valhalla.matrix(FROM, [TO], client=mock_client(handler))

def test_walk_times_uses_matrix_and_falls_back_per_stop(monkeypatch):
    monkeypatch.setattr(valhalla, "matrix", lambda o, t, client=None: [(216, 276), None])
    walks = service.walk_times(FROM, {7: TO, 8: TO})
    assert walks[7] == WalkEstimate(duration_s=216, distance_m=276, method="valhalla")
    assert walks[8].method == "fallback" and walks[8].duration_s > 0

def test_walk_times_all_fallback_when_valhalla_fails(monkeypatch):
    def fail(o, t, client=None):
        raise valhalla.ValhallaError("down")
    monkeypatch.setattr(valhalla, "matrix", fail)
    walks = service.walk_times(FROM, {7: TO})
    walk_m = service._straight_m(*FROM, *TO) * service.DETOUR_FACTOR
    assert walks[7] == WalkEstimate(duration_s=round(walk_m / service.WALK_SPEED_MPS),
                                    distance_m=round(walk_m), method="fallback")

def test_walk_times_empty_targets_skips_valhalla(monkeypatch):
    monkeypatch.setattr(valhalla, "matrix", lambda *a, **k: pytest.fail("called"))
    assert service.walk_times(FROM, {}) == {}
```

（`WalkEstimate` 從 `app.api.schemas` import。）

- [ ] **Step 2: 跑測試確認失敗**

Run: `PY -m pytest tests/gis/test_walk.py -q`
Expected: FAIL，`AttributeError: ... has no attribute 'matrix'` / `'walk_times'`

- [ ] **Step 3: 實作**
  - `valhalla.matrix`：POST `{valhalla_url}/sources_to_targets`，body `{"sources": [origin], "targets": [...], "costing": "pedestrian", "units": "kilometers"}`（點寫成 `{"lat", "lon"}`）。讀 `sources_to_targets[0]`；長度 ≠ `len(targets)` → `ValhallaError`；`time` 為 `None` → 那格 `None`；否則 `(round(time), round(distance * 1000))`。例外處理、log 寫法照 `route()`（只記錯誤類型）。
  - `gis.service`：抽出 `_fallback_walk(lat1, lon1, lat2, lon2) -> tuple[int, int]`（回 `(duration_s, distance_m)`），`walk_route` 改用它（DRY）。`walk_times` 呼叫 `valhalla.matrix`（透過模組屬性，測試才 patch 得到）；`ValhallaError` → 全部 `_fallback_walk`；單格 `None` → 那格 `_fallback_walk`。

- [ ] **Step 4: 跑測試確認通過**

Run: `PY -m pytest tests/gis -q`
Expected: 全部 PASS（含原本的 `walk_route` 測試）

- [ ] **Step 5: Commit**

```bash
git add backend/app/modules/gis/valhalla.py backend/app/modules/gis/service.py backend/tests/gis/test_walk.py
git commit -m "feat(gis): walk times for many stops via Valhalla matrix"
```

---

### Task 2: 設定 + 推薦的純計算（`assess`、`rank`、`reason_text`）

**Files:**
- Modify: `backend/app/core/config.py`（`Settings` 加兩個欄位）
- Create: `backend/app/modules/recommendation/__init__.py`（空）
- Create: `backend/app/modules/recommendation/service.py`
- Test: `backend/tests/recommendation/__init__.py`（若其他測試資料夾有就照做）、`backend/tests/recommendation/test_logic.py`

**Interfaces:**
- Produces（`app.modules.recommendation.service`）：
  - `assess(stop: StopCandidate, eta: EtaEstimate, walk: WalkEstimate, at: datetime, deadline: datetime | None, buffer_s: int) -> RecommendationItem` — 前提：`eta.status` 不是 `passed`／`no_data`。`reason` 填主推薦句型。
  - `rank(items: list[RecommendationItem]) -> list[RecommendationItem]` — 排序鍵：`(not feasible, walk.duration_s, STATUS_ORDER[eta.status], stop.id)`，`STATUS_ORDER = {live: 0, stale: 1, historical: 2, schedule_only: 3}`。
  - `reason_text(eta: EtaEstimate, walk: WalkEstimate, at: datetime) -> str`

- [ ] **Step 1: 寫失敗的測試**（`tests/recommendation/test_logic.py`；用小 helper 造 `StopCandidate`／`EtaEstimate`／`WalkEstimate`，不用 DB）

| 測試名 | 輸入 | 斷言 |
|---|---|---|
| `test_assess_slack_uses_eta_low_walk_and_buffer` | at 18:00，eta_low 18:44，eta 19:00，walk 120 s，buffer 180 | `slack_s == 44*60 - 120 - 180`，`feasible is True` |
| `test_assess_negative_slack_is_infeasible` | at 18:43，同上 | `slack_s < 0`，`feasible is False` |
| `test_assess_deadline_before_eta_is_infeasible` | at 18:00，eta 19:00，deadline 18:30 | `feasible is False`（slack 仍 > 0） |
| `test_assess_deadline_after_eta_is_feasible` | deadline 19:30 | `feasible is True` |
| `test_risks_follow_status_location_and_walk` | `stale` + `approx_nearby_number` + walk `fallback` | `risks == ["gps_stale", "approx_location", "walk_fallback"]` |
| `test_risks_empty_for_live_exact_valhalla` | `live` + `exact` + `valhalla` | `risks == []` |
| `test_risks_historical_and_schedule_only` | 各一個 | `["historical_only"]`、`["schedule_only"]` |
| `test_rank_feasible_then_walk_then_freshness_then_id` | 4 個 item：不可行但走最短；可行 walk 300 `schedule_only` id 5；可行 walk 300 `live` id 9；可行 walk 200 id 7 | 順序 id `7, 9, 5`，不可行的排最後 |
| `test_reason_text_schedule_only` | at 18:00，eta 19:00 `schedule_only`，walk 240 s | `== "走路 4 分鐘，車子預計 19:00 到（只有表定時間），到了大約等 56 分鐘。"` |
| `test_reason_text_sources` | live／historical／stale | 括號內分別是 `即時 GPS`、`依過去紀錄`、`GPS 已過期` |

`reason_text` 規則：走路分鐘 = `max(1, round(walk.duration_s / 60))`；車子時間 = `eta.eta` 轉臺北時間 `%H:%M`；等待分鐘 = `max(0, round(((eta.eta - at).total_seconds() - walk.duration_s) / 60))`。

- [ ] **Step 2: 跑測試確認失敗**

Run: `PY -m pytest tests/recommendation -q`
Expected: FAIL，`ModuleNotFoundError: app.modules.recommendation`

- [ ] **Step 3: 實作** `config.py` 的 `recommend_buffer_s: int = 180`、`recommend_max_walk_targets: int = 10`（加註解指向 spec §5、§4）；`service.py` 的三個函式。`slack_s = int((eta.eta_low - at).total_seconds()) - walk.duration_s - buffer_s`。風險順序固定：狀態 → 位置 → 步行。

- [ ] **Step 4: 跑測試確認通過**

Run: `PY -m pytest tests/recommendation tests/core -q`
Expected: 全部 PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/config.py backend/app/modules/recommendation backend/tests/recommendation
git commit -m "feat(recommendation): score, rank and explain candidate stops"
```

---

### Task 3: `recommend()` 串流程 + API 換真資料

**Files:**
- Modify: `backend/app/modules/recommendation/service.py`（加 `recommend`）
- Modify: `backend/app/api/recommendations.py`
- Modify: `backend/app/api/fixtures.py`（刪 `recommendation()`；`nearby_stops`、`stop_eta`、`_STOPS`、`_today_slots` 只被它用就一起刪，`chat()` 留著）
- Modify: `backend/tests/api/test_contract.py:17-37`
- Test: `backend/tests/recommendation/test_service.py`

**Interfaces:**
- Consumes: Task 1 `gis.walk_times`；Task 2 `assess`、`rank`、`reason_text`；既有 `gis.find_nearby_stops(session, lat, lon, radius_m, at)`、`eta.estimate_many(session, stop_ids, at) -> dict[int, EtaEstimate]`。
- Produces: `recommend(session: Session, lat: float, lon: float, at: datetime, deadline: datetime | None = None, radius_m: int = 500) -> RecommendationResponse`

- [ ] **Step 1: 寫失敗的測試**（`tests/recommendation/test_service.py`，用 `db_session`、`add_stop`；`monkeypatch.setattr(valhalla, "matrix", fake)`，`fake` 記下收到的 targets，每點回 `(120, 100)`）

時間：`2026-10-05`（星期一，`day_index` 1）`18:00` 臺北；時段 `(1, "general", time(19, 0), time(19, 0))` → `schedule_only`，`eta_low` 18:44。

| 測試名 | 資料 | 斷言 |
|---|---|---|
| `test_recommend_primary_and_alternatives` | 4 個點，dlat 0.001～0.004 | `primary` 不是 None；`len(alternatives) == 2`；`primary.slack_s == 44*60 - 120 - 180`；`alternatives[0].reason.startswith("備案：")`；`message is None` |
| `test_recommend_single_feasible_has_no_alternatives` | 1 個點 | `alternatives == []` |
| `test_recommend_all_infeasible_has_message` | 1 個點，at 18:50 | `primary is None`、`alternatives == []`、`message == "附近 500 公尺內目前沒有確定趕得上的收運點。"` |
| `test_recommend_no_general_stop_today` | 1 個點，只有 `day_index` 2 的時段 | `primary is None`、`message == "附近 500 公尺內今天沒有收一般垃圾的點。"`；fake 沒被呼叫 |
| `test_recommend_holiday_skips_walk` | 1 個點，時段 `day_index` 6，at `2026-10-10T18:00`（國慶日，星期六） | `message` 是假日文字；fake 沒被呼叫 |
| `test_recommend_walks_only_nearest_targets` | 12 個點 | fake 收到 10 個 targets |
| `test_recommend_excludes_passed` | 2 個點，其中 1 個有今天 `evidence_at ≤ at` 的到點（`add_arrival`） | 回應裡沒有那個點的 id |

- [ ] **Step 2: 跑測試確認失敗**

Run: `PY -m pytest tests/recommendation/test_service.py -q`
Expected: FAIL，`ImportError: cannot import name 'recommend'`

- [ ] **Step 3: 實作 `recommend`**（順序照 spec §4）

```text
假日 (at 轉臺北的日期 ∈ national_holidays) → 回假日訊息
stops = find_nearby_stops(...)；etas = estimate_many(session, [s.id ...], at)
open = [s for s in stops if s.id in etas and etas[s.id].status not in (passed, no_data)]
若沒有任何 status ≠ no_data 的點 → 回「沒有收一般垃圾」訊息
picked = open[:recommend_max_walk_targets]          # stops 已依直線距離排好
walks = walk_times((lat, lon), {s.id: (s.lat, s.lon) for s in picked})
ranked = rank([assess(...)]) 只留 feasible
沒有 → 回「都不可行」訊息；有 → primary = ranked[0]，alternatives = ranked[1:3]，備案 reason 前加「備案：」（model_copy）
```

API：`recommend(req, session = Depends(get_session))` 呼叫 `service.recommend(session, req.lat, req.lon, resolve_at(req.at), req.deadline, req.radius_m)`（`req.deadline` 是 `TaipeiDatetime`，schema 已轉成臺北時間，直接傳；不要對它用 `resolve_at`，因為 `None` 會變成「現在」）。

- [ ] **Step 4: 改 contract 測試** — `test_contract.py` 四個 `/recommendations` 測試從 `client` 改成 `client_with_db`。`test_recommendation_shape` 加 `add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])`、patch `valhalla.matrix`、request 帶 `"at": "2026-10-05T18:00:00"`；斷言 `primary["eta"]["status"] == "schedule_only"`、`set(body) == {"at", "primary", "alternatives", "message"}`。其他三個只驗 `at`，空 DB 即可。

- [ ] **Step 5: 跑全部測試**

Run: `PY -m pytest -q`
Expected: 全部 PASS，數量 = 開工前 + 新增

- [ ] **Step 6: Commit**

```bash
git add backend/app/modules/recommendation/service.py backend/app/api/recommendations.py backend/app/api/fixtures.py backend/tests/api/test_contract.py backend/tests/recommendation/test_service.py
git commit -m "feat(recommendation): serve real recommendations"
```

---

### Task 4: 真 Valhalla 手動確認 + 文件

**Files:**
- Modify: `DESIGN.md`（FR-07、§3 Recommendation Engine 列、§12 實作狀態列、changelog；**只 stage 自己的段落**）
- Modify: `docs/architecture/api-reference.md` §2.5（例子換掉 `[假資料]`，寫三種 `message`）
- Modify: `docs/plans/2026-11-25-work-items.md`（C3、C5、E1 狀態）
- Modify: `docs/specs/2026-12-08-recommendation-design.md`（狀態改「已實作」，附手動確認結果）

- [ ] **Step 1: 手動打一次真的 Valhalla**（需要 Docker 和本機開發 DB）

在 `backend/` 下，`HOST_DATABASE_URL` 指向開發 DB，用臺中車站附近（公開地點）和測試段的一天：

```bash
PYTHONIOENCODING=utf-8 PY -c "from datetime import datetime; from app.core.clock import TAIPEI; from app.core.config import get_settings; from app.db.session import get_engine; from sqlalchemy.orm import Session; from app.modules.recommendation.service import recommend; s = Session(get_engine(get_settings().host_database_url)); print(recommend(s, 24.1372, 120.6869, datetime(2026, 11, 16, 18, 0, tzinfo=TAIPEI)).model_dump_json(indent=1))"
```

Expected: `primary` 有值，`walk.method == "valhalla"`，`reason` 是中文句子。把 primary 的 id、步行、slack 記進 spec（不要記使用者座標以外的私人資料；車站是公開地點）。若 Valhalla 掛了，記「降級為 fallback」並說明。

- [ ] **Step 2: 更新文件**
  - `DESIGN.md`：FR-07、Recommendation Engine 兩列改 `Implemented / Verified（部分）`，寫「pytest + 2026-12-08 本機真 Valhalla 打一次；趕上率未評估」；changelog 加一版。
  - `api-reference.md` §2.5：例子的 `reason` 換成真句型，表格補三種 `message`。
  - work-items：C3、C5、E1 標 ✅（2026-12-08）；E1 註明「趕上率未做」。

- [ ] **Step 3: 跑全部測試**

Run: `PY -m pytest -q`
Expected: 全部 PASS

- [ ] **Step 4: Commit**（`DESIGN.md` 用 `git hash-object` + `git update-index --cacheinfo` 只 stage 自己的段落；先 `git diff --cached` 確認沒有 d1–d7 那段）

```bash
git commit -m "docs(recommendation): record implementation status"
```
