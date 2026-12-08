# Chat Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `POST /chat` 改用 Claude 回答。Claude 只能透過 `recommend_stops` 和 `nearby_stops` 這 2 個工具拿資料。回應格式不改。

**Architecture:** 新增 `backend/app/modules/agent/` 模組：
- `tools.py`：工具的定義、輸入檢查、執行，以及拿掉座標。
- `service.py`：自己寫的工具呼叫迴圈，最多 3 輪，之後用 `tool_choice: none` 收尾。

另外新增 `backend/app/core/rate_limit.py`，做全站每分鐘的次數限制。API 層只負責：檢查次數、呼叫 `agent.chat()`、把錯誤轉成 429 或 503。Claude client 和 limiter 都用 FastAPI dependency 提供，測試時可以換成假的。

**Tech Stack:** Python 3.12、FastAPI、SQLAlchemy 2、`anthropic` 官方 Python SDK（2.x）、pytest。

**Spec:** `docs/specs/2026-12-08-chat-design.md`。每個 Task 開工前，先讀對應的段落。

**跑測試：**
- 在 `backend/` 下執行 `$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`，下面簡寫成 `PY -m pytest`。
- DB 測試要 Docker 的 `db` 在跑。
- 開工前先跑一次。2026-12-08 是 172 passed。

**分支：** `feat/chat`，從 `feat/recommendations` 開出，因為它要用推薦模組。PR #19 合併以後，才能開 PR 到 `main`。

## Global Constraints

- `ChatRequest`、`ChatResponse` **不改**（`backend/app/api/schemas.py`）。
- 函式一律把 `at`（臺北時間、有時區的 datetime）當參數傳進去，不讀系統時鐘。
- 工具的輸入**沒有** `lat`、`lon`、`at`，由後端帶入。
- 送給 Claude 的內容**不能有座標**：
  - 不能有使用者的 `lat`/`lon`。
  - 工具結果要先遞迴拿掉所有 `lat`、`lon` 欄位，才能交給 Claude。
  - App 拿到的 `tool_results` 保留完整資料。
- Log 不記問題內容、回答內容、座標，也不記 API Key（`AGENTS.md` §9.4）。
- API Key 不寫進程式，也不進 Git。`.env.example` 只寫名稱 `ANTHROPIC_API_KEY=`。
- 設定（`Settings`，照抄）：

  | 設定 | 值 |
  |---|---|
  | `anthropic_api_key` | `""`，`repr=False` |
  | `chat_model` | `"claude-haiku-5-5"` |
  | `chat_effort` | `"low"` |
  | `chat_max_tokens` | `4096` |
  | `chat_max_tool_rounds` | `3` |
  | `chat_timeout_s` | `15.0` |
  | `chat_max_retries` | `1` |
  | `chat_rate_limit_per_min` | `10` |

- 呼叫 Claude 時：
  - 不送 `thinking`。Haiku 5.5 預設就是 adaptive。
  - 不送 `temperature`、`top_p`、`top_k`。在 Haiku 5.5 上，非預設值會回 400。
  - 不送 `fallbacks`。Haiku 5.5 不支援。
  - 思考深度用 `output_config={"effort": settings.chat_effort}`。
  - 每輪把 `response.content` **原封不動**放回 assistant 訊息。thinking block 不能拿掉。
- 錯誤碼（照抄）：
  - 超過次數：`429` `rate_limited`
  - Claude 不能用：`503` `chat_unavailable`
- 拒答時固定回 `這個問題我沒辦法回答。`
- 測試**不連外**：Claude 一律用假的 client，不花錢。
- Commit message：
  - 英文，Conventional Commits 格式。
  - 結尾加 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。
  - 只 add 自己改的檔案。
  - `DESIGN.md` 有別人還沒 commit 的修改，只 stage 自己的段落：用 `git hash-object -w` 加 `git update-index --cacheinfo`，以 `HEAD:DESIGN.md` 為底；插入位置用「行開頭」找，不要用第一個找到的子字串。

## Review Focus

1. **Claude 一直要查工具、停不下來：** 第 4 次呼叫必須帶 `tool_choice: none`，而且一定要結束。不能無限迴圈，也不能回 500 → Task 3 `test_chat_forces_answer_after_max_rounds`。
2. **工具結果裡藏著座標：** 收運點的 `lat`/`lon` 在巢狀物件裡（`primary.stop.lat`、`stops[].stop.lon`），一樣要拿掉 → Task 2 `test_strip_coords_removes_nested`，以及 Task 3 `test_chat_sends_no_coordinates`。
3. **Claude 給了亂七八糟的工具輸入**（例如 `deadline: "七點"`、`radius_m: 5000`、不存在的工具）：回 `is_error` 的工具結果讓它重來，不能 500 → Task 2 `test_run_tool_rejects_bad_input`，以及 Task 3 `test_chat_tool_error_goes_back_to_claude`。
4. **沒有 Key 或 Claude 掛掉：** 回 503，而且其他 API 照常 → Task 3 `test_chat_api_error_is_unavailable`，以及 Task 4 `test_chat_unavailable_is_503`。
5. **Claude 回的內容只有 thinking、沒有文字**（被 `max_tokens` 截斷）：回 503，不能回空字串 → Task 3 `test_chat_empty_text_is_unavailable`。

---

### Task 1: 套件、設定、次數限制

**Files:**
- Modify: `backend/pyproject.toml`
- Modify: `backend/app/core/config.py`
- Modify: `.env.example`
- Create: `backend/app/core/rate_limit.py`
- Test: `backend/tests/core/test_rate_limit.py`、`backend/tests/core/test_config.py`（沒有就建）

**Interfaces:**
- Produces:
  - `Settings` 加上 Global Constraints 的 8 個欄位。`get_settings()` 讀 `ANTHROPIC_API_KEY`，沒有就是 `""`。
  - `RateLimiter(limit: int, window_s: float = 60.0)`，方法 `allow(now: float) -> bool`。滑動視窗：過去 `window_s` 秒內，允許的次數少於 `limit` 就記一筆、回 `True`，否則回 `False`，而且不記。

- [ ] **Step 1: 安裝套件**

  `pyproject.toml` 的 `dependencies` 加 `"anthropic>=2.18,<3"`。2026-12-08 PyPI 最新是 2.18.0，架構師已同意新增。

  執行：`PY -m pip install -e ".[dev]"`
  預期：裝好 `anthropic 2.18.x`。

- [ ] **Step 2: 確認 SDK 的行為（不連外、不花錢）**

  執行下面的指令，把結果寫進 ledger：

  ```bash
  env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN ANTHROPIC_PROFILE=__none__ PY -c "
  import anthropic, inspect
  print(anthropic.__version__)
  try:
      c = anthropic.Anthropic(base_url='http://127.0.0.1:9', max_retries=0)
      print('output_config' in inspect.signature(c.messages.create).parameters)
      c.messages.create(model='claude-haiku-5-5', max_tokens=16, messages=[{'role':'user','content':'hi'}])
  except Exception as e:
      print(type(e).__mro__)
  "
  ```

  - `base_url` 指向本機一個沒開的 port，所以就算有憑證也不會真的打到 Anthropic。
  - 預期第 1 行是版本號（2.18.x）。
  - 第 2 行印出 `True`，代表 `messages.create` 接受 `output_config`。
  - 第 3 行印出「沒有憑證」或「連不上」時丟出的例外，以及它的父類別。如果建 client 時就出錯，就沒有第 2 行，直接印出例外。

  **Ruling 規則：** 如果這個例外**不是** `anthropic.AnthropicError` 的子類別（例如 `TypeError`），Task 3 的 `_create` 要把那個類別也接住，轉成 `ChatUnavailable`。

- [ ] **Step 3: 寫失敗的測試**

  ```python
  # tests/core/test_rate_limit.py
  from app.core.rate_limit import RateLimiter

  def test_allows_up_to_limit_then_blocks():
      rl = RateLimiter(limit=10)
      assert all(rl.allow(now=100.0 + i) for i in range(10))
      assert rl.allow(now=110.0) is False

  def test_recovers_after_window():
      rl = RateLimiter(limit=2)
      assert rl.allow(now=0.0) and rl.allow(now=1.0)
      assert rl.allow(now=59.9) is False
      assert rl.allow(now=60.5) is True   # the call at 0.0 has left the window

  # tests/core/test_config.py
  def test_chat_settings_defaults(monkeypatch):
      monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
      get_settings.cache_clear()
      s = get_settings()
      assert s.chat_model == "claude-haiku-5-5" and s.chat_rate_limit_per_min == 10
      assert s.anthropic_api_key == "sk-test"
      assert "sk-test" not in repr(s)
      get_settings.cache_clear()
  ```

  如果 `tests/core/test_config.py` 已經存在，就把測試加在裡面，並沿用它的 import。

- [ ] **Step 4: 跑測試，確認失敗**

  執行：`PY -m pytest tests/core -q`
  預期：FAIL。原因是 `ModuleNotFoundError: app.core.rate_limit`，以及 `Settings` 沒有 `chat_model`。

- [ ] **Step 5: 實作**

  - `rate_limit.py`：用 `collections.deque` 存時間戳。
  - `config.py`：
    - 加 8 個欄位，`anthropic_api_key` 用 `field(default="", repr=False)`。
    - `get_settings()` 傳 `anthropic_api_key=env.get("ANTHROPIC_API_KEY", "")`。
  - `.env.example` 最後加：

    ```text

    # Claude API key for /chat (docs/specs/2026-12-08-chat-design.md). Leave empty to use `ant auth login`.
    ANTHROPIC_API_KEY=
    ```

- [ ] **Step 6: 跑測試，確認通過**

  執行：`PY -m pytest -q`
  預期：全部 PASS，比開工前多 3 個。

- [ ] **Step 7: Commit**

  ```bash
  git add backend/pyproject.toml backend/app/core/config.py backend/app/core/rate_limit.py .env.example backend/tests/core/test_rate_limit.py backend/tests/core/test_config.py
  git commit -m "feat(chat): add anthropic SDK, chat settings and rate limiter"
  ```

---

### Task 2: 工具（`agent/tools.py`）

**Files:**
- Create: `backend/app/modules/agent/__init__.py`（空的）
- Create: `backend/app/modules/agent/tools.py`
- Test: `backend/tests/agent/test_tools.py`

**Interfaces:**
- Consumes:
  - `recommendation.service.recommend(session, lat, lon, at, deadline=None, radius_m=500) -> RecommendationResponse`
  - `gis.service.find_nearby_stops(session, lat, lon, radius_m, at) -> list[StopCandidate]`
  - `eta.service.estimate_many(session, stop_ids, at) -> dict[int, EtaEstimate]`
- Produces:
  - `TOOLS: list[dict]`：2 個工具定義（`name`、`description`、`input_schema`）。
    - `recommend_stops` 的 schema：`{"type": "object", "properties": {"deadline": {"type": "string", "description": ...}}, "additionalProperties": False}`
    - `nearby_stops` 的 schema：`{"type": "object", "properties": {"radius_m": {"type": "integer", "minimum": 100, "maximum": 1000}}, "additionalProperties": False}`
  - `class ToolError(Exception)`：訊息是給 Claude 看的錯誤說明，用中文。
  - `parse_deadline(text: str, at: datetime) -> datetime`：接受 `HH:MM`（24 小時制），回傳 `at` 那天（臺北時間）的那個時刻。格式錯就 raise `ToolError`。
  - `strip_coords(data)`：遞迴拿掉 dict 裡 key 是 `lat` 或 `lon` 的項目。list 和 dict 都要往下找，回傳新物件，不改原本的。
  - `run_tool(session, name: str, args: dict, lat: float, lon: float, at: datetime) -> dict`：回傳完整、可以轉成 JSON 的 dict（`model_dump(mode="json")`）。
    - `recommend_stops` 回 `RecommendationResponse` 的 dump。
    - `nearby_stops` 回 `{"stops": [{"stop": StopCandidate dump, "eta": EtaEstimate dump 或 None}]}`，取直線最近的 10 個。
    - 工具名稱不認得、有多餘的參數、型別或範圍錯，都 raise `ToolError`。

- [ ] **Step 1: 寫失敗的測試**

  資料沿用 `tests/conftest.py` 的 `add_stop`、`USER`、`MONDAY`（2026-12-07 18:00，星期一）。Valhalla 用 `monkeypatch.setattr(valhalla, "matrix", lambda o, t, client=None: [(120, 100)] * len(t))`。

  ```python
  def test_parse_deadline_uses_day_of_at():
      assert parse_deadline("19:05", MONDAY) == MONDAY.replace(hour=19, minute=5)

  @pytest.mark.parametrize("bad", ["七點", "25:00", "19", ""])
  def test_parse_deadline_rejects(bad):
      with pytest.raises(ToolError):
          parse_deadline(bad, MONDAY)

  def test_strip_coords_removes_nested():
      data = {"lat": 1, "primary": {"stop": {"id": 3, "lat": 2, "lon": 3}}, "stops": [{"stop": {"lon": 4, "address": "x"}}]}
      assert strip_coords(data) == {"primary": {"stop": {"id": 3}}, "stops": [{"stop": {"address": "x"}}]}
      assert data["lat"] == 1  # original untouched

  def test_run_tool_recommend(db_session, add_stop, matrix):
      sid = add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])
      out = run_tool(db_session, "recommend_stops", {"deadline": "20:00"}, *USER, MONDAY)
      assert out["primary"]["stop"]["id"] == sid

  def test_run_tool_nearby_limits_to_10(db_session, add_stop):
      for n in range(1, 13):
          add_stop(n, dlat=0.0003 * n, slots=[(1, "general", time(19, 0), time(19, 0))])
      out = run_tool(db_session, "nearby_stops", {}, *USER, MONDAY)
      assert len(out["stops"]) == 10 and out["stops"][0]["eta"]["status"]

  @pytest.mark.parametrize("name,args", [
      ("recommend_stops", {"deadline": "七點"}),
      ("nearby_stops", {"radius_m": 5000}),
      ("nearby_stops", {"radius_m": "far"}),
      ("nearby_stops", {"lat": 24.0}),
      ("delete_everything", {}),
  ])
  def test_run_tool_rejects_bad_input(db_session, name, args):
      with pytest.raises(ToolError):
          run_tool(db_session, name, args, *USER, MONDAY)

  def test_tools_have_no_location_inputs():
      for t in TOOLS:
          assert not {"lat", "lon", "at"} & set(t["input_schema"]["properties"])
  ```

  `matrix` 是本檔自己的 fixture，做的事就是上面那個 monkeypatch。

- [ ] **Step 2: 跑測試，確認失敗**

  執行：`PY -m pytest tests/agent/test_tools.py -q`
  預期：FAIL，原因是 `ModuleNotFoundError: app.modules.agent`。

- [ ] **Step 3: 實作 `tools.py`**

  照上面的 Interfaces 寫。
  - 輸入檢查可以用 pydantic model（`extra="forbid"`），`ValidationError` 轉成 `ToolError`。
  - `bool` 不算整數。
  - 工具的 `description` 用中文，說清楚什麼時候該用這個工具。
  - 使用者的位置和時間由系統自動帶入，`description` 裡不要叫 Claude 提供。

- [ ] **Step 4: 跑測試，確認通過**

  執行：`PY -m pytest -q`
  預期：全部 PASS。

- [ ] **Step 5: Commit**

  ```bash
  git add backend/app/modules/agent/__init__.py backend/app/modules/agent/tools.py backend/tests/agent/test_tools.py
  git commit -m "feat(chat): add recommend_stops and nearby_stops tools"
  ```

  如果 `tests/agent/` 需要 `__init__.py`，比照 `tests/recommendation/` 的做法。

---

### Task 3: 工具呼叫迴圈（`agent/service.py`）

**Files:**
- Create: `backend/app/modules/agent/service.py`
- Test: `backend/tests/agent/test_service.py`

**Interfaces:**
- Consumes：Task 2 的 `TOOLS`、`ToolError`、`run_tool`、`strip_coords`；Task 1 的 `Settings`。
- Produces:
  - `SYSTEM_PROMPT: str`：照 spec §6 寫。
  - `REFUSAL_REPLY = "這個問題我沒辦法回答。"`
  - `class ChatUnavailable(Exception)`
  - `get_claude_client() -> anthropic.Anthropic`：用 `@lru_cache`。
    - 呼叫方式：`anthropic.Anthropic(api_key=settings.anthropic_api_key or None, timeout=settings.chat_timeout_s, max_retries=settings.chat_max_retries)`。
    - 給 API 層的 `Depends` 用。
    - 如果 Task 1 Step 2 顯示「建 client 時就會出錯」，這裡要把那個錯誤轉成 `ChatUnavailable`。Task 4 的 dependency 再把它轉成 503。
  - `chat(session, client, message: str, lat: float, lon: float, at: datetime) -> ChatResponse`

- [ ] **Step 1: 寫失敗的測試**

  測試要用一個假的 client，規格如下：
  - 用 `FakeClient(responses)` 建立，照順序回 `SimpleNamespace` 做的回應。
  - 每個回應有這些欄位：`content`（一串 block，每個 block 有 `type`，以及 `text` 或 `id`/`name`/`input`）、`stop_reason`、`usage`（`input_tokens`、`output_tokens`）、`_request_id`。
  - 每次呼叫 `client.messages.create(**kw)` 時，把收到的 `kw` 存進 `calls`。如果要回的東西是 Exception，就直接 raise。
  - helper：`text(s)`、`tool_use(id, name, input)`、`thinking()`（`type="thinking"`, `thinking=""`）、`resp(blocks, stop_reason)`。

  ```python
  def test_chat_direct_answer(db_session):
      c = FakeClient([resp([thinking(), text("好的")], "end_turn")])
      r = chat(db_session, c, "你好", *USER, MONDAY)
      assert r.reply == "好的" and r.tool_results == [] and r.at == MONDAY
      kw = c.calls[0]
      assert kw["model"] == "claude-haiku-5-5" and kw["output_config"] == {"effort": "low"}
      assert "thinking" not in kw and "temperature" not in kw
      assert "2026-12-07 18:00" in str(kw["messages"][0]["content"])

  def test_chat_runs_tool_and_returns_results(db_session, add_stop, matrix):
      sid = add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])
      first = resp([thinking(), tool_use("t1", "recommend_stops", {})], "tool_use")
      c = FakeClient([first, resp([text("去測試路1號")], "end_turn")])
      r = chat(db_session, c, "去哪倒", *USER, MONDAY)
      assert r.tool_results[0]["tool"] == "recommend_stops"
      assert r.tool_results[0]["result"]["primary"]["stop"]["id"] == sid
      assert "lat" in r.tool_results[0]["result"]["primary"]["stop"]       # App keeps coordinates
      second = c.calls[1]["messages"]
      assert second[1] == {"role": "assistant", "content": first.content}  # thinking passed back as-is
      assert second[2]["content"][0]["tool_use_id"] == "t1"

  def test_chat_sends_no_coordinates(db_session, add_stop, matrix):
      add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])
      c = FakeClient([resp([tool_use("t1", "nearby_stops", {})], "tool_use"), resp([text("ok")], "end_turn")])
      chat(db_session, c, "附近有什麼", *USER, MONDAY)
      sent = json.dumps([k["messages"] for k in c.calls], ensure_ascii=False, default=str)
      assert '"lat"' not in sent and '"lon"' not in sent
      assert str(USER[0]) not in sent and str(USER[1]) not in sent

  def test_chat_tool_error_goes_back_to_claude(db_session):
      c = FakeClient([resp([tool_use("t1", "recommend_stops", {"deadline": "七點"})], "tool_use"),
                      resp([text("請用 HH:MM")], "end_turn")])
      r = chat(db_session, c, "七點前", *USER, MONDAY)
      block = c.calls[1]["messages"][2]["content"][0]
      assert block["is_error"] is True
      assert "error" in r.tool_results[0]

  def test_chat_forces_answer_after_max_rounds(db_session, add_stop, matrix):
      loop = [resp([tool_use(f"t{i}", "nearby_stops", {})], "tool_use") for i in range(3)]
      c = FakeClient(loop + [resp([text("最後回答")], "end_turn")])
      r = chat(db_session, c, "q", *USER, MONDAY)
      assert r.reply == "最後回答" and len(c.calls) == 4
      assert [k["tool_choice"] for k in c.calls] == [{"type": "auto"}] * 3 + [{"type": "none"}]

  def test_chat_refusal_returns_fixed_reply(db_session):
      c = FakeClient([resp([], "refusal")])
      assert chat(db_session, c, "q", *USER, MONDAY).reply == "這個問題我沒辦法回答。"

  def test_chat_api_error_is_unavailable(db_session):
      err = anthropic.APIConnectionError(request=httpx.Request("POST", "http://x"))
      with pytest.raises(ChatUnavailable):
          chat(db_session, FakeClient([err]), "q", *USER, MONDAY)

  def test_chat_empty_text_is_unavailable(db_session):
      with pytest.raises(ChatUnavailable):
          chat(db_session, FakeClient([resp([thinking()], "max_tokens")]), "q", *USER, MONDAY)
  ```

  其他要求：
  - `httpx.Request` 那行：如果 SDK 2.x 要的是 `httpx2.Request`（看 Task 1 Step 2 的結果），就改用 `httpx2`。
  - 另外加一個測試：用 `caplog` 確認 log 裡沒有問題原文、沒有座標，但有呼叫次數。

- [ ] **Step 2: 跑測試，確認失敗**

  執行：`PY -m pytest tests/agent/test_service.py -q`
  預期：FAIL，原因是 `ModuleNotFoundError: app.modules.agent.service`。

- [ ] **Step 3: 實作 `chat()`**

  流程照 spec §4。迴圈的骨架如下（這段要照做）：

  ```text
  messages = [user: f"現在時間：{at 的臺北時間:%Y-%m-%d %H:%M}（臺北）\n\n{message}"]
  for call in range(max_rounds + 1):
      final = call == max_rounds
      resp = _create(client, messages, tool_choice={"type": "none"} if final else {"type": "auto"})
      if resp.stop_reason == "refusal": return REFUSAL_REPLY 和目前的 tool_results
      uses = resp.content 裡 type == "tool_use" 的 block
      if final 或 resp.stop_reason != "tool_use" 或 沒有 uses:
          reply = 所有 text block 接起來後 strip；空的就 raise ChatUnavailable
          return
      messages += assistant(resp.content), user([每個 use 一個 tool_result，放在同一則訊息])
  ```

  - `_create` 送出的參數：`model`、`max_tokens`、`system=SYSTEM_PROMPT`、`tools=TOOLS`、`tool_choice`、`messages`、`output_config`。
  - `_create` 會接住 `anthropic.AnthropicError`（再加上 Task 1 Step 2 的 Ruling 要求的類別），然後：
    - log 只記錯誤類型名稱和 `status_code`（如果有的話）；
    - 改成 raise `ChatUnavailable`。
  - 工具結果交給 Claude 前的格式：`json.dumps(strip_coords(result), ensure_ascii=False)`。
  - `ToolError` 的處理：給 Claude 的是 `{"type": "tool_result", "tool_use_id", "content": str(e), "is_error": True}`，`tool_results` 那邊記成 `{"tool", "input", "error": str(e)}`。
  - 結束時用 logger `garbagego.chat` 記一行：呼叫次數、工具名稱、input/output tokens 合計、request id。

- [ ] **Step 4: 跑測試，確認通過**

  執行：`PY -m pytest -q`
  預期：全部 PASS。

- [ ] **Step 5: Commit**

  ```bash
  git add backend/app/modules/agent/service.py backend/tests/agent/test_service.py
  git commit -m "feat(chat): answer with Claude through a bounded tool loop"
  ```

---

### Task 4: 接上 API，拿掉假資料

**Files:**
- Modify: `backend/app/api/chat.py`
- Delete: `backend/app/api/fixtures.py`
- Test: `backend/tests/api/test_contract.py`（加 chat 的測試）

**Interfaces:**
- Consumes：Task 3 的 `chat`、`ChatUnavailable`、`get_claude_client`；Task 1 的 `RateLimiter`。
- Produces:
  - `get_chat_limiter() -> RateLimiter`：用 `@lru_cache`，`limit = settings.chat_rate_limit_per_min`。
  - 路由：`chat(req, session=Depends(get_session), client=Depends(get_claude_client), limiter=Depends(get_chat_limiter))`
    - 先跑 `limiter.allow(time.monotonic())`，不通過就 `HTTPException(429, "rate_limited")`。
    - 接著呼叫 `agent.chat(..., resolve_at(req.at))`。
    - 遇到 `ChatUnavailable` 就 `HTTPException(503, "chat_unavailable")`。
    - `get_claude_client` 如果在 dependency 階段就 raise `ChatUnavailable`，一樣要回 503。做法：在 `chat.py` 包一層 dependency 去轉換，不能變成 500。

- [ ] **Step 1: 寫失敗的測試**

  - 用 `client_with_db` 的 app 時，要另外 override `get_claude_client`（換成 Task 3 的 `FakeClient`）和 `get_chat_limiter`（每個測試給新的 `RateLimiter(limit=2)`）。
  - `FakeClient` 要搬到 `tests/agent/fakes.py`，讓兩邊共用。

  需要拿到 app 時，比照 `conftest.py` 的 `client_with_db`，在測試檔裡寫一個 fixture，例如 `chat_client(db_session)`，回傳 `(TestClient, fake)`。

  ```python
  BODY = {"message": "去哪倒", "lat": USER[0], "lon": USER[1], "at": "2026-12-07T18:00:00"}

  def test_chat_shape(chat_client):
      c, fake = chat_client([resp([text("好")], "end_turn")])
      r = c.post("/chat", json=BODY)
      assert r.status_code == 200
      assert r.json() == {"reply": "好", "tool_results": [], "at": "2026-12-07T18:00:00+08:00"}

  def test_chat_rate_limited(chat_client):
      c, _ = chat_client([resp([text("好")], "end_turn")] * 3)
      assert [c.post("/chat", json=BODY).status_code for _ in range(3)] == [200, 200, 429]
      assert c.post("/chat", json=BODY).json()["error"]["code"] == "rate_limited"

  def test_chat_unavailable_is_503(chat_client):
      c, _ = chat_client([anthropic.APIConnectionError(request=...)])
      r = c.post("/chat", json=BODY)
      assert r.status_code == 503 and r.json()["error"]["code"] == "chat_unavailable"

  def test_chat_validation_does_not_count(chat_client):
      c, _ = chat_client([resp([text("好")], "end_turn")] * 2)
      for _ in range(3):
          assert c.post("/chat", json={**BODY, "message": ""}).status_code == 422
      assert c.post("/chat", json=BODY).status_code == 200
  ```

- [ ] **Step 2: 跑測試，確認失敗**

  執行：`PY -m pytest tests/api/test_contract.py -q`
  預期：新測試 FAIL，因為 `reply` 還是 `[假資料]...`，也沒有 429、503。

- [ ] **Step 3: 實作**

  - 改 `chat.py`。
  - 刪掉 `fixtures.py`。刪之前先用 `grep -rn "fixtures" backend/app` 確認沒有別人在用。

- [ ] **Step 4: 跑測試，確認通過**

  執行：`PY -m pytest -q`
  預期：全部 PASS。`test_openapi_lists_all_endpoints` 也要過。

- [ ] **Step 5: Commit**

  ```bash
  git add backend/app/api/chat.py backend/app/api/fixtures.py backend/tests/api/test_contract.py backend/tests/agent/fakes.py backend/tests/agent/test_service.py
  git commit -m "feat(chat): serve /chat from Claude with rate limit and 503 fallback"
  ```

---

### Task 5: 文件

**Files:**
- Modify: `docs/architecture/api-reference.md`
- Modify: `docs/architecture/backend-architecture.md`
- Modify: `DESIGN.md`（只 stage 自己的段落）
- Modify: `docs/plans/2026-11-25-work-items.md`
- Modify: `docs/specs/2026-12-08-chat-design.md`

- [ ] **Step 1: `api-reference.md`**

  - 第 18 行的總表：`/chat` 的「假資料」改成真的。
  - §2.7：
    - 拿掉「現在是空陣列」。
    - 補上 `tool_results` 的格式（spec §7）。
    - 補上錯誤表：`429 rate_limited`、`503 chat_unavailable`、拒答時的固定句。
    - 範例改成真的格式。範例裡的回答要標「示意」，不能寫成真的 Claude 輸出。
  - 註明：工具結果裡的座標不會送給 Claude。

- [ ] **Step 2: `backend-architecture.md`**

  - 第 145 行 agent 那列、第 216 行 `/chat` 那列：「待定」改成指向 spec。

- [ ] **Step 3: `DESIGN.md`**

  - LLM Agent 那幾列（約第 111、373 行）的狀態改成 `Implemented / Unverified`。理由：只有 Mock 測試，還沒用真的 Key 打過。
  - 加一筆 changelog `v0.12`，放在 `| v0.11 |` 那行的後面。
  - 用 `git hash-object` 的方法，只 stage 自己改的段落。

- [ ] **Step 4: 工作清單和 spec**

  - `2026-11-25-work-items.md`：
    - E3 標 ✅，註明「Mock 測試；真的 Claude 未實測」。
    - E2 註明「`.env.example` 已加名稱；Key 尚未申請」。
  - spec 的狀態改成「已實作」，並連到本計畫。

- [ ] **Step 5: 檢查並 Commit**

  執行：`git diff --cached --stat`
  預期：只有上面 5 個檔案，而且 `DESIGN.md` 只有自己的段落。

  ```bash
  git commit -m "docs(chat): document the real /chat endpoint"
  ```

---

## 完成後（不在任務內）

- 跑全部測試，再做整個分支的審查。
- **真的 Claude 實測 1 次**：需要 Key（或 `ant auth login`），而且會花一點錢。**先問架構師**再做。

