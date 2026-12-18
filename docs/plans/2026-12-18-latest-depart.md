# 用 depart 查不到時給最晚出發時間 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 當 `recommend(..., depart=...)` 找不到趕得上的點時，在 `message` 後面補上「最晚 HH:MM 出發，可以趕上 X（車預計 HH:MM 到）」。

**Architecture:** 只改 `recommendation/service.py` 的 `recommend()`：在「找不到」那條分支，用 `at`（現在）重新挑一次候選點。已經算過走路時間的點直接沿用，其餘點用 `walk_fn` 補算。每個點算 `latest = eta_low − walk − buffer`，從 `at <= latest < start` 的點裡挑 `latest` 最大的。API 格式不變。`/chat` 的 prompt 加一條規則。

**Tech Stack:** Python、FastAPI、SQLAlchemy、PostGIS、pytest

**Spec:** `docs/specs/2026-12-18-latest-depart-design.md`

## Global Constraints

- 新句子的格式固定為：`{depart:%H:%M} 出發，附近 {radius_m} 公尺內沒有確定趕得上的收運點。最晚 {latest:%H:%M} 出發，可以趕上{address}（車預計 {eta:%H:%M} 到）。`
  - 所有時間都用 `TAIPEI` 時區顯示。
  - `address` 用 `StopCandidate.address`。
- `latest = eta.eta_low − walk.duration_s − settings.recommend_buffer_s`，不另外取整數，靠 `%H:%M` 捨去秒數。
- 只有在 `start != at`、而且 `feasible` 是空的時候才算。沒有符合的點時，`message` 維持原本的 `NONE_FEASIBLE_DEPART_MESSAGE`。
- 不改 `RecommendationResponse`／`RecommendationItem` 的 schema，也不改 `recommend()` 的參數。
- 測試指令：在 `backend/` 底下跑 `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`。DB 測試需要 Docker Desktop 開著。

## Review Focus

1. **候選點的車已經 `passed` 或 `maybe_passed`**：不能拿來當建議。候選點要用跟 `open_stops` 一樣的 status 過濾。
2. **超過 10 個候選點**：用 `at` 取候選點時，一樣只取最近的 `recommend_max_walk_targets` 個，不要整個 500 公尺內的點全部丟去 Valhalla。
3. **`latest` 剛好等於 `at`**：要算進來。`latest` 剛好等於 `start`：照理在主流程就會被判定趕得上，所以不會走到這裡；條件就用 `< start`。
4. **算出來的建議時間要真的趕得上**：用同一組 `_slack_s`，代入 `latest` 時 slack 要等於 0，不能出現負數。
5. **主流程已經算過走路的點**：不能再送去 `walk_fn`；全部都算過時，`walk_fn` 一次都不要呼叫（`test_recommend_latest_departure_reuses_walks` 會檢查）。

---

### Task 1: `recommend()` 算最晚出發時間

**Files:**
- Modify: `backend/app/modules/recommendation/service.py:18-21`（常數）、`:105-116`（過濾與找不到的分支）
- Test: `backend/tests/recommendation/test_service.py`
- Modify: `docs/architecture/api-reference.md:244`（message 表格）

**Interfaces:**
- Consumes: 現有的 `_slack_s`、`_in_time`、`STATUS_ORDER`、`WalkFn`、`gis.walk_times`
- Produces: 常數 `LATEST_DEPART_MESSAGE = "最晚 {latest:%H:%M} 出發，可以趕上{address}（車預計 {eta:%H:%M} 到）。"`，接在 `NONE_FEASIBLE_DEPART_MESSAGE` 後面。Task 2 不使用它。

測試裡的時間都用預設設定換算：表定時間 −9 分鐘 = `eta_low`、`matrix_calls` 走路 120 秒、緩衝 180 秒。

| 班表 | eta | eta_low | latest |
|---|---|---|---|
| AFTERNOON | 15:15 | 15:06 | 15:01 |
| EVENING | 19:00 | 18:51 | 18:46 |
| LATE | 19:30 | 19:21 | 19:16 |

- [ ] **Step 1: 改兩個既有測試，並寫新的失敗測試**

既有的兩個測試都是 AFTERNOON、9:00、depart 19:00，現在要多出那句建議（這是預期中的行為改變）：

```python
NO_DEPART_HIT = "19:00 出發，附近 500 公尺內沒有確定趕得上的收運點。"
LATEST_1 = NO_DEPART_HIT + "最晚 15:01 出發，可以趕上臺中市西區測試路1號（車預計 15:15 到）。"

# test_recommend_depart_after_all_trucks_has_message 與
# test_recommend_depart_none_feasible_message_names_departure：
#   assert r.message == LATEST_1
```

新測試：

```python
def test_recommend_latest_departure_picks_latest_stop(db_session, add_stop, matrix_calls):
    add_stop(1, dlat=0.001, slots=AFTERNOON)
    add_stop(2, dlat=0.002, slots=EVENING)
    r = run(db_session, at(9, 0), depart=at(19, 0))
    assert r.message == NO_DEPART_HIT + "最晚 18:46 出發，可以趕上臺中市西區測試路2號（車預計 19:00 到）。"


def test_recommend_latest_departure_none_when_nothing_catchable_now(db_session, add_stop, matrix_calls):
    add_stop(1, slots=EVENING)
    r = run(db_session, at(18, 50), depart=at(19, 0))
    assert r.message == NO_DEPART_HIT


def test_recommend_latest_departure_respects_deadline(db_session, add_stop, matrix_calls):
    add_stop(1, dlat=0.001, slots=AFTERNOON)
    add_stop(2, dlat=0.002, slots=EVENING)
    r = run(db_session, at(9, 0), depart=at(19, 0), deadline=at(16, 0))
    assert r.message == LATEST_1


def test_recommend_latest_departure_reuses_walks(db_session, add_stop, matrix_calls):
    add_stop(1, slots=LATE)  # open at 19:17 with no walk, too late with the 2-min walk
    r = run(db_session, at(9, 0), depart=at(19, 17))
    assert r.message == ("19:17 出發，附近 500 公尺內沒有確定趕得上的收運點。"
                         "最晚 19:16 出發，可以趕上臺中市西區測試路1號（車預計 19:30 到）。")
    assert len(matrix_calls) == 1


def test_recommend_latest_departure_floors_to_minute(db_session, add_stop, matrix_calls):
    add_stop(1, slots=AFTERNOON)
    walk90 = lambda origin, targets: {i: WalkEstimate(duration_s=90, distance_m=100, method="valhalla")
                                      for i in targets}
    r = run(db_session, at(9, 0), depart=at(19, 0), walk_fn=walk90)
    assert "最晚 15:01 出發" in r.message  # 15:06 - 1.5 min - 3 min = 15:01:30


def test_recommend_latest_departure_none_when_truck_already_due(db_session, add_stop, matrix_calls):
    # at 15:20 the AFTERNOON truck (eta_low 15:06) is already due or passed, so nothing is open from now
    add_stop(1, slots=AFTERNOON)
    r = run(db_session, at(15, 20), depart=at(19, 0))
    assert r.message == NO_DEPART_HIT
```

在 import 加上 `from app.api.schemas import EtaStatus, WalkEstimate`。

- [ ] **Step 2: 跑測試，確認會失敗**

Run: `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q tests/recommendation/test_service.py`
Expected: 以下 6 個 FAIL（message 少了「最晚…」那句）：改過的 2 個、`picks_latest_stop`、`respects_deadline`、`reuses_walks`、`floors_to_minute`。`none_when_nothing_catchable_now` 和 `none_when_truck_already_due` 已經會 PASS，它們是保護用的。如果結果跟這裡寫的不一樣，先查清楚原因再往下做。

- [ ] **Step 3: 實作**

在 `service.py`：
- 把 `open_stops` 的過濾抽成 `_open_stops(stops, etas, start, deadline, buffer_s) -> list[StopCandidate]`。主流程用 `start` 呼叫，找最晚出發時用 `at` 呼叫。
- 新增 `_latest_departure(...) -> tuple[datetime, StopCandidate, EtaEstimate] | None`，只在 `not feasible and start != at` 時呼叫：
  1. 候選點 = `_open_stops(..., at, ...)[:recommend_max_walk_targets]`。
  2. 已經在 `walks` 裡的點直接沿用，其餘點用 `walk_fn` 補算。沒有要補算的點時，不呼叫 `walk_fn`。
  3. 每個點算 `latest`，只留 `at <= latest < start` 的點。
  4. 依 `(-latest, walk.duration_s, STATUS_ORDER[status], stop.id)` 排序，取第一個。
- 有結果時，`message = NONE_FEASIBLE_DEPART_MESSAGE.format(...) + LATEST_DEPART_MESSAGE.format(latest=…, address=…, eta=…)`，所有時間都要 `.astimezone(TAIPEI)`。

- [ ] **Step 4: 跑測試，確認通過**

Run: `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`
Expected: 全部通過，總數 = 371 + 6 = 377。

- [ ] **Step 5: 更新 API 文件並 commit**

在 `docs/architecture/api-reference.md` 第 244 行底下加一列：「同上，但現在出發還趕得上某點」→ `{HH:MM} 出發，附近 {radius_m} 公尺內沒有確定趕得上的收運點。最晚 {HH:MM} 出發，可以趕上{address}（車預計 {HH:MM} 到）。`

```bash
git add backend/app/modules/recommendation/service.py backend/tests/recommendation/test_service.py docs/architecture/api-reference.md
git commit -m "feat(recommendation): name the latest departure that still works when depart finds nothing"
```

---

### Task 2: `/chat` prompt 規則與文件同步

**Files:**
- Modify: `backend/app/modules/agent/service.py`（`SYSTEM_PROMPT`，加在「使用者說的出發時間比現在早…」那條後面）
- Test: `backend/tests/agent/test_service.py`
- Modify: `docs/specs/2026-12-08-chat-design.md` §6、`docs/specs/2026-12-18-latest-depart-design.md`（狀態與 §8 實作結果）、`DESIGN.md:374`（只改這一行）

**Interfaces:**
- Consumes: Task 1 的 message 格式（Claude 只會看到文字）

- [ ] **Step 1: 寫失敗測試**

```python
def test_system_prompt_forbids_inventing_departure_times():
    for word in ("不要自己建議出發時間", "最晚"):
        assert word in SYSTEM_PROMPT
```

- [ ] **Step 2: 跑測試，確認會失敗**

Run: `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q tests/agent/test_service.py -k inventing`
Expected: FAIL

- [ ] **Step 3: 在 `SYSTEM_PROMPT` 加規則**

照抄這句：`- 沒有趕得上的點時，不要自己建議出發時間；message 有寫「最晚幾點出發」就照著講，沒寫就說今天這附近沒有趕得上的車。`

- [ ] **Step 4: 跑全部測試**

Run: `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`
Expected: 378 passed

- [ ] **Step 5: 用真的 Claude 驗收**

複製 `C:/Users/ryanyeh/AppData/Roaming/orca/chat-scratch/5bd129290c8c9e7b3fb79aaad65622ad/realmode.py`，把題目換成：「今天 19:00 出發去倒」、「我晚上8點才下班，附近還有垃圾車嗎？」。用本機 DB 的環境變數執行（見 memory）。
Expected: 回答裡的時間要跟工具 `message` 的「最晚 HH:MM」一致；如果 message 沒有這句，Claude 不能自己編出發時間。

- [ ] **Step 6: 同步文件並 commit**

- 在 chat-design §6 加一行說明這條規則。
- latest-depart spec 的狀態改成 `Implemented / Unverified`，並加上 §8，記錄實跑結果與測試數。
- `DESIGN.md:374` 的測試數改成 378，補一句「用 depart 查不到時會給最晚出發時間」。
- `DESIGN.md` 只 stage `@@ -374` 這個 hunk，第 369 行是使用者自己的改動，不要動。

```bash
git add backend/app/modules/agent/service.py backend/tests/agent/test_service.py docs/specs/2026-12-08-chat-design.md docs/specs/2026-12-18-latest-depart-design.md docs/plans/2026-12-18-latest-depart.md
git diff -U0 DESIGN.md | awk '/^diff|^index|^---|^\+\+\+/{print;next} /^@@/{keep=($0 ~ /^@@ -374 /)} keep' | git apply --cached --unidiff-zero
git commit -m "fix(chat): never invent a departure time; use the latest one the tool gives"
```
