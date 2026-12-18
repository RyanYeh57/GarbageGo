# /chat 出發時間與反問 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `recommend_stops` 可以填「今天幾點出發」，Claude 碰到說不清楚的時間會先反問。

**Architecture:** `recommendation.recommend` 加 keyword 參數 `depart`，用 `start = max(at, depart)` 取代 3 處「從什麼時候開始算」的 `at`；ETA 仍用 `at` 估。`agent/tools.py` 把 `depart`（HH:MM）轉成 datetime 傳進去；`SYSTEM_PROMPT` 加反問與選 `depart`／`deadline` 的規則。

**Tech Stack:** Python 3.12、FastAPI、SQLAlchemy 2.0、PostGIS、pytest。

**Spec:** `docs/specs/2026-12-18-chat-depart-time-design.md`

## Global Constraints

- 測試指令（在 `backend/`）：`$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`。Docker Desktop 要開、`db` 容器要 healthy。基準：351 passed。
- `recommend(...)` 的 `depart` 加在**參數列最後**（`walk_fn` 後面）。`app/api/recommendations.py:15` 用位置傳 `radius_m`，不能動到它的位置。
- 不改 `GET /recommendations` 的 request schema；不改 `ChatRequest` / `ChatResponse`。
- `depart` 只認今天：格式 `HH:MM`（24 小時制），臺北時間，日期取 `at` 的臺北日期。
- `depart` 比 `at` 早 → 當作 `at`，不報錯。
- 反問時的兩句範例文字固定為：「今天 19:00 出發去倒」、「今天 19:00 前要倒完」（時間換成使用者說的）。
- 工作目錄有使用者自己沒提交的檔案（`DESIGN.md` 第 369 行、`docs/research/opendata-api-check.md`、`docs/final/`、`docs/proposal/*`、`layout/`、`期末專題.md`）：**不可 stage**。`DESIGN.md` 只 stage 自己的 hunk：`git diff -U0 DESIGN.md | awk '/^diff|^index|^---|^\+\+\+/{print;next} /^@@/{keep = ($0 ~ /^@@ -<你的行號>/)} keep' > p.patch && git apply --cached --unidiff-zero p.patch`。
- Commit message 英文，結尾 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。

## Review Focus

1. 近的 10 個點都太早來、第 11 個點出發後才來 → 仍要找到第 11 個（`open_stops` 篩選必須用 `start`）。Task 1 測試釘住。
2. `deadline` 比 `depart` 早（使用者講反了）→ 回 `NONE_FEASIBLE_MESSAGE`，不能炸。Task 1 測試釘住。
3. `depart` 比現在早 → 結果跟沒給完全一樣（slack 數值相同）。Task 1 測試釘住。
4. `GET /recommendations` 行為不變（位置參數 `radius_m`）→ 既有 API 測試全綠即可；Task 1 Step 4 跑全套。
5. 國定假日給 `depart` → 仍回假日訊息。Task 1 測試釘住。

---

### Task 1: `recommend` 支援出發時間

**Files:**
- Modify: `backend/app/modules/recommendation/service.py:87-112`
- Test: `backend/tests/recommendation/test_service.py`

**Interfaces:**
- Produces: `recommend(session, lat, lon, at, deadline=None, radius_m=500, eta_options=EtaOptions(), walk_fn=None, depart: datetime | None = None) -> RecommendationResponse`

- [ ] **Step 1: Write the failing tests**（加在 `test_service.py` 最後；沿用檔內 `at()`、`run()`、`matrix_calls`、`add_stop`、`MONDAY`）

```python
AFTERNOON = [(1, "general", time(15, 15), time(15, 15))]
LATE = [(1, "general", time(19, 30), time(19, 30))]


def test_recommend_depart_skips_stops_before_departure(db_session, add_stop, matrix_calls):
    add_stop(1, dlat=0.001, slots=AFTERNOON)
    late = add_stop(2, dlat=0.003, slots=LATE)
    r = run(db_session, at(9, 0), depart=at(19, 0))
    assert r.primary.stop.id == late
    assert r.alternatives == []


def test_recommend_without_depart_picks_nearest(db_session, add_stop, matrix_calls):
    near = add_stop(1, dlat=0.001, slots=AFTERNOON)
    add_stop(2, dlat=0.003, slots=LATE)
    assert run(db_session, at(9, 0)).primary.stop.id == near


def test_recommend_depart_slack_and_wait_count_from_departure(db_session, add_stop, matrix_calls):
    add_stop(1, slots=LATE)
    r = run(db_session, at(9, 0), depart=at(19, 0))
    eta_low_min = 30 + get_settings().schedule_offset_low_min  # minutes after 19:00
    assert r.primary.slack_s == eta_low_min * 60 - 120 - 180
    assert "大約等 28 分鐘" in r.primary.reason  # 19:30 - 19:00 - 2 min walk


def test_recommend_depart_before_now_is_same_as_now(db_session, add_stop, matrix_calls):
    add_stop(1, slots=EVENING)
    assert run(db_session, at(18, 0), depart=at(17, 0)) == run(db_session, at(18, 0))


def test_recommend_depart_with_deadline(db_session, add_stop, matrix_calls):
    ok = add_stop(1, dlat=0.001, slots=LATE)
    add_stop(2, dlat=0.002, slots=[(1, "general", time(20, 30), time(20, 30))])
    r = run(db_session, at(9, 0), depart=at(19, 0), deadline=at(20, 0))
    assert r.primary.stop.id == ok
    assert r.alternatives == []


def test_recommend_deadline_before_depart_has_message(db_session, add_stop, matrix_calls):
    add_stop(1, slots=LATE)
    r = run(db_session, at(9, 0), depart=at(19, 0), deadline=at(18, 0))
    assert r.primary is None
    assert r.message == "附近 500 公尺內目前沒有確定趕得上的收運點。"


def test_recommend_depart_after_all_trucks_has_message(db_session, add_stop, matrix_calls):
    add_stop(1, slots=AFTERNOON)
    r = run(db_session, at(9, 0), depart=at(19, 0))
    assert r.primary is None
    assert r.message == "附近 500 公尺內目前沒有確定趕得上的收運點。"


def test_recommend_depart_reaches_past_ten_early_stops(db_session, add_stop, matrix_calls):
    for n in range(1, 11):
        add_stop(n, dlat=0.0003 * n, slots=AFTERNOON)
    late = add_stop(11, dlat=0.0033, slots=LATE)
    r = run(db_session, at(9, 0), depart=at(19, 0))
    assert r.primary.stop.id == late
    assert len(matrix_calls[0]) == 1


def test_recommend_depart_on_holiday_keeps_holiday_message(db_session, add_stop, matrix_calls):
    holiday = date(2026, 10, 10)  # National Day, a Saturday (day_index 6)
    add_stop(1, slots=[(6, "general", time(19, 30), time(19, 30))])
    r = run(db_session, at(9, 0, day=holiday), depart=at(19, 0, day=holiday))
    assert r.primary is None
    assert r.message == "今天是國定假日，停止沿街收運，請查環保局國定假日定點班表"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q tests/recommendation/test_service.py -k "depart or without_depart"`
Expected: 帶 `depart` 的測試 FAIL，訊息 `unexpected keyword argument 'depart'`；`test_recommend_without_depart_picks_nearest` PASS（它釘住既有行為）。

- [ ] **Step 3: Implement `depart` in `recommend`**

`start = at if depart is None else max(at, depart)`。`open_stops` 的 `_slack_s(..., start, 0, ...)`、`assess(..., start, ...)` 改用 `start`；`find_nearby_stops`、`estimate_many`、假日判斷、回傳的 `at` 仍用 `at`。docstring 補一句 `depart`。

- [ ] **Step 4: Run tests**

Run: `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`
Expected: 全部 PASS（351 + 9 = 360）。

- [ ] **Step 5: Commit**

```bash
git add backend/app/modules/recommendation/service.py backend/tests/recommendation/test_service.py
git commit -m "feat(recommendation): count feasibility from a later departure time"
```

### Task 2: `/chat` 工具參數、反問規則與文件

**Files:**
- Modify: `backend/app/modules/agent/tools.py`（`TOOLS[0]`、`_RecommendArgs`、`parse_deadline`、`run_tool`）
- Modify: `backend/app/modules/agent/service.py`（`SYSTEM_PROMPT`）
- Test: `backend/tests/agent/test_tools.py`、`backend/tests/agent/test_service.py`
- Docs: `docs/specs/2026-12-08-chat-design.md` §5、`docs/architecture/api-reference.md`（`recommend_stops` 工具說明）、`DESIGN.md`（LLM Agent 列）、`docs/specs/2026-12-18-chat-depart-time-design.md`（狀態 → Implemented，加實作結果）

**Interfaces:**
- Consumes: Task 1 的 `recommend(..., depart=...)`
- Produces: `parse_hhmm(text: str, at: datetime, field: str) -> datetime`（取代 `parse_deadline`；錯誤訊息 `f"{field} 格式錯誤：{text!r}，請用 24 小時制 HH:MM，例如 19:30。"`）

- [ ] **Step 1: Write the failing tests**

`test_tools.py`：把 import 的 `parse_deadline` 換成 `parse_hhmm`，既有兩個 `parse_deadline` 測試改呼叫 `parse_hhmm(..., "deadline")`；`@pytest.mark.parametrize("name,args", ...)` 的錯誤參數清單加上 `("recommend_stops", {"depart": "7pm"})`、`("recommend_stops", {"depart": 7})`。新增：

```python
def test_parse_hhmm_names_field_in_error():
    with pytest.raises(ToolError, match="depart 格式錯誤"):
        parse_hhmm("7pm", MONDAY, "depart")


def test_recommend_tool_has_depart():
    props = next(t for t in TOOLS if t["name"] == "recommend_stops")["input_schema"]["properties"]
    assert set(props) == {"deadline", "depart"}


def test_run_tool_recommend_with_depart(db_session, add_stop, matrix):
    add_stop(1, dlat=0.001, slots=EVENING)
    late = add_stop(2, dlat=0.003, slots=[(1, "general", time(20, 30), time(20, 30))])
    out = run_tool(db_session, "recommend_stops", {"depart": "20:00"}, *USER, MONDAY)
    assert out["primary"]["stop"]["id"] == late
```

`test_service.py`：

```python
def test_system_prompt_asks_back_on_ambiguous_time():
    for word in ("depart", "deadline", "出發去倒", "前要倒完", "不要呼叫工具"):
        assert word in SYSTEM_PROMPT
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q tests/agent`
Expected: FAIL，`ImportError: cannot import name 'parse_hhmm'`（整個 `test_tools.py` 收集失敗）；`test_system_prompt_asks_back_on_ambiguous_time` FAIL。

- [ ] **Step 3: Implement**

- `tools.py`：`parse_deadline` 改名 `parse_hhmm(text, at, field)`；`_RecommendArgs` 加 `depart: StrictStr | None = None`；`TOOLS[0]` 加 spec §4.1 的 `depart` 屬性（description 照抄），工具 description 補一句「使用者說幾點出發時填 depart」；`run_tool` 兩個欄位都用 `parse_hhmm`，傳 `depart=` 給 `recommend`。
- `service.py` `SYSTEM_PROMPT`：照 spec §4.3 加 4 條規則。第 1 條須含「不要呼叫工具」與兩句範例「今天 19:00 出發去倒」「今天 19:00 前要倒完」；第 2 條寫明 `depart` 與 `deadline` 各對應哪種說法。

- [ ] **Step 4: Run tests**

Run: `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`
Expected: 全部 PASS（360 + 4 新測試 + 2 新參數組 = 366）。

- [ ] **Step 5: 本機真資料（spec A9，不 commit 腳本）**

在 `backend/`，`DATABASE_URL` 換成 `127.0.0.1`（`export DATABASE_URL="$(grep '^DATABASE_URL=' ../.env | cut -d= -f2- | sed 's/@db:/@127.0.0.1:/')"`），`PYTHONPATH=.`，呼叫 `run_tool(session, "recommend_stops", {"depart": "19:00"}, 24.14497, 120.67628, <今天 09:00 臺北>)`。
Expected: `primary.eta.eta` 在 19:00 之後；`primary` 地址在台灣大道一段 300–450 號附近（2026-12-18 實測 433 號 19:02，270 m）。不給 `depart` 時 primary 仍是中華路一段143號。

- [ ] **Step 6: 文件**

- `2026-12-08-chat-design.md` §5 的 `recommend_stops` 列、`api-reference.md` 的工具說明：加 `depart`（HH:MM，今天，比現在早當作現在）。
- `DESIGN.md` LLM Agent 列：補「`recommend_stops` 可帶 `depart`；時間說不清楚時反問」，測試數改成 Step 4 的實際數字，狀態 `Implemented / Unverified`（真 Claude 未測）。
- 本 spec：狀態改 `Implemented / Unverified`，加 §7 實作結果（測試數、A9 實測輸出）。

- [ ] **Step 7: Commit**

```bash
git add backend/app/modules/agent/tools.py backend/app/modules/agent/service.py backend/tests/agent/test_tools.py backend/tests/agent/test_service.py docs/specs/2026-12-08-chat-design.md docs/architecture/api-reference.md docs/specs/2026-12-18-chat-depart-time-design.md
# DESIGN.md：只 stage 自己的 hunk（見 Global Constraints）
git commit -m "feat(chat): add depart to recommend_stops and ask back on ambiguous times"
```
