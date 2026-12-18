# 問答對話紀錄 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 網頁問答可以接著問：網頁記住這段對話，每次把最近 5 輪一起送給 `/chat`，Claude 照前面的對話理解這一句。

**Architecture:** `POST /chat` 加選填 `history`（後端不存）；`agent.chat` 把歷史排成 user/assistant 文字訊息放在這一句前面；提示詞改成「看得到前幾輪，但數字要重查」。網頁 `chatStore` 從一題改成 `turns` 清單，回答頁一輪一輪往下排。

**Tech Stack:** FastAPI + Pydantic v2、pytest；React + Vite + Vitest（web/）。

**Spec:** `docs/specs/2026-12-18-chat-history-design.md`

## Global Constraints

- `history` 選填、預設 `[]`、最多 **5** 輪，舊到新；`question` 1–500 字；`reply` 1–4000 字；超過回 422。Response 格式不變。
- 不送 `history` 時，行為跟現在完全一樣（Android 相容）。
- 「現在時間：YYYY-MM-DD HH:MM（臺北）」只加在最新這一句。只送文字，不送上一輪的工具結果。
- log 不記對話內容（問題、回答、歷史都不記）。
- 網頁：只帶 `ready` 的輪；失敗的不帶；`closed` 清空全部；不存 localStorage。
- 不改 Android、不處理 Markdown 顯示、不改工具輪數／逾時／rate limit。
- `DESIGN.md` 有使用者沒 commit 的修改（約 369 行 d1～d7 那段），**只 stage 我們自己的 hunk**；`docs/research/opendata-api-check.md`、`docs/final/`、`docs/proposal/*`、`layout/`、`期末專題.md` 一律不碰。

## Review Focus

1. 上一題還在「思考中」又送出新問題（例如直接開 `/chat/new`）：舊請求被取消，舊的那輪不能永遠卡在「思考中」→ Task 3 `asking again while thinking replaces the unanswered turn`。
2. 中間有一題失敗後接著問：失敗那輪不進 `history`，但畫面上還看得到 → Task 3 `leaves failed turns out of the history`。
3. 聊超過 5 輪：畫面全部保留，只送最近 5 輪 → Task 3 `sends at most the last 5 turns`。
4. 有歷史時 log 不能出現歷史內容 → Task 1 `test_chat_log_leaves_out_history`。
5. 歷史是網頁送來的、可以被改：提示詞要求數字這一輪重查 → Task 2 prompt 測試；真的 Claude 行為只能在 Task 5 實測。

---

### Task 1: 後端 `/chat` 收 `history`

**Files:**
- Modify: `backend/app/api/schemas.py:151-155`
- Modify: `backend/app/modules/agent/service.py:91-94`（`chat` 簽名與 `messages` 起始值）
- Modify: `backend/app/api/chat.py:39`
- Test: `backend/tests/agent/test_service.py`、`backend/tests/api/test_contract.py`

**Interfaces:**
- Produces: `class ChatTurn(BaseModel)`：`question: str = Field(min_length=1, max_length=500)`、`reply: str = Field(min_length=1, max_length=4000)`；`ChatRequest.history: list[ChatTurn] = Field(default_factory=list, max_length=5)`。
- Produces: `chat(session, client, message: str, lat: float, lon: float, at: datetime, history: Sequence[ChatTurn] = ()) -> ChatResponse`。

- [ ] **Step 1: 寫失敗測試**（`test_service.py`，沿用 `FakeClient`/`resp`/`text`/`MONDAY`/`USER`）

```python
def test_chat_sends_history_before_the_question(db_session):
    c = FakeClient([resp([text("好")], "end_turn")])
    history = [ChatTurn(question="晚上 7 點要倒垃圾", reply="你是 19:00 出發，還是 19:00 前要倒完？")]
    chat(db_session, c, "出發", *USER, MONDAY, history)
    sent = c.calls[0]["messages"]
    assert sent[0] == {"role": "user", "content": "晚上 7 點要倒垃圾"}
    assert sent[1] == {"role": "assistant", "content": "你是 19:00 出發，還是 19:00 前要倒完？"}
    assert sent[2]["role"] == "user" and sent[2]["content"].endswith("出發")
    assert "現在時間" in sent[2]["content"] and "現在時間" not in sent[0]["content"]


def test_chat_log_leaves_out_history(db_session, caplog):
    c = FakeClient([resp([text("好")], "end_turn")])
    with caplog.at_level(logging.INFO, logger="garbagego.chat"):
        chat(db_session, c, "出發", *USER, MONDAY, [ChatTurn(question="我家在秘密路3號", reply="舊回答內容")])
    assert "秘密路" not in caplog.text and "舊回答內容" not in caplog.text
```

`test_contract.py`：

```python
def test_chat_accepts_history(chat_client):
    c, fake = chat_client([resp([text_block("好")], "end_turn")])
    r = c.post("/chat", json={**BODY, "history": [{"question": "q", "reply": "a"}]})
    assert r.status_code == 200 and len(fake.calls[0]["messages"]) == 3


@pytest.mark.parametrize("history", [
    [{"question": "q", "reply": "a"}] * 6,
    [{"question": "q", "reply": "a" * 4001}],
    [{"question": "", "reply": "a"}],
    [{"question": "q" * 501, "reply": "a"}],
])
def test_chat_rejects_bad_history(chat_client, history):
    c, fake = chat_client([])
    assert c.post("/chat", json={**BODY, "history": history}).status_code == 422
    assert fake.calls == []
```

- [ ] **Step 2: 跑測試確認失敗**

Run（在 `backend/`）：`$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q tests/agent/test_service.py tests/api/test_contract.py -k "history"`
Expected: FAIL / ImportError（`ChatTurn` 不存在）。

- [ ] **Step 3: 實作**：`schemas.py` 加 `ChatTurn` 與 `history`；`service.chat` 先把每輪展開成 `{"role":"user","content":question}`、`{"role":"assistant","content":reply}`，最後才加原本帶「現在時間」的那句；`chat.py` 傳 `req.history`。log 行不變。

- [ ] **Step 4: 跑全部後端測試**

Run：`$USERPROFILE/venvs/garbagego/Scripts/python.exe -m pytest -q`
Expected: 全過（379 + 新增 6 = 385 passed）。需要 Docker Desktop 開著（DB 測試）。

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/schemas.py backend/app/modules/agent/service.py backend/app/api/chat.py backend/tests/agent/test_service.py backend/tests/api/test_contract.py
git commit -m "feat(chat): accept recent conversation history in /chat"
```

### Task 2: 提示詞改成看得到前幾輪

**Files:**
- Modify: `backend/app/modules/agent/service.py:39-40`（`SYSTEM_PROMPT`）
- Test: `backend/tests/agent/test_service.py:170-172`

- [ ] **Step 1: 改測試**：`test_system_prompt_limits_offers_and_follow_ups` 改檢查 `("工具做不到", "跟工具結果不一樣")`；新增：

```python
def test_system_prompt_reads_history_but_requeries_numbers():
    for word in ("最近幾輪", "這一輪重新用工具查", "不要沿用前面回答裡的數字"):
        assert word in SYSTEM_PROMPT
    for gone in ("看不到上一句", "記住之前的對話"):
        assert gone not in SYSTEM_PROMPT
```

- [ ] **Step 2: 跑測試確認失敗**：`... -m pytest -q tests/agent/test_service.py -k system_prompt` → FAIL。

- [ ] **Step 3: 改 `SYSTEM_PROMPT`**：
  - 第 39 行「工具做不到」清單刪掉「、記住之前的對話」。
  - 第 40 行整條換成（照抄）：「- 你看得到這段對話最近幾輪。使用者說「那 19:30 呢」「出發」「好」，照前面的對話理解。但時間、ETA、地址、步行時間、距離，一律這一輪重新用工具查，不要沿用前面回答裡的數字。」

- [ ] **Step 4: 跑全部後端測試** → 全過（386 passed）。

- [ ] **Step 5: Commit** `feat(chat): let the prompt use earlier turns but re-query numbers`

### Task 3: 網頁 store 與 API 帶歷史

**Files:**
- Modify: `web/src/data/models.ts`（加 `ChatTurn`）
- Modify: `web/src/data/api.ts:79-83`
- Modify: `web/src/feature/chat/chatStore.ts`
- Test: `web/src/data/api.test.ts`、`web/src/feature/stores.test.ts:159-209`

**Interfaces:**
- Produces（models.ts）：`export interface ChatTurn { question: string; reply: string }`
- Produces（api.ts）：`chat(message: string, origin: Origin, history: ChatTurn[], signal?: AbortSignal)`；`history` 空的時候 body 不放這個欄位。
- Produces（chatStore.ts）：`export const MAX_HISTORY_TURNS = 5`；`export interface Turn { question: string; answer: Answer }`；`ChatState = { draft: string; turns: Turn[] }`；`export function historyOf(turns: Turn[]): ChatTurn[]`（只取 `ready`，取最後 5 輪，`reply` = `answer.reply`）。
- Reducer：`ask` 去掉最後一輪若還是 `thinking`，再加 `{ question, answer: thinking }`；`answered` 改最後一輪；`closed` → `turns: []`。
- Effect：`api.chat(last.question, origin, historyOf(turns.slice(0, -1)), signal)`。

- [ ] **Step 1: 寫失敗測試**

`api.test.ts`：
```ts
it('sends history only when there is some', async () => {
  const fetch = useFetch(respond({ reply: '好', tool_results: [], at: '2026-11-23T18:49:00+08:00' }))
  await createApi().chat('那 19:30 呢', ORIGIN, [{ question: '問', reply: '答' }])
  expect(JSON.parse(fetch.mock.lastCall![1].body as string)).toEqual({
    message: '那 19:30 呢', ...ORIGIN, history: [{ question: '問', reply: '答' }],
  })
})
```
既有 `posts JSON bodies` 改成 `chat('哪裡丟垃圾？', ORIGIN, [])`，預期 body 不變（沒有 `history`）。

`stores.test.ts` 的 `describe('chat')`：既有測試改成讀 `chat.get().turns.at(-1)!.answer`，`ask` helper 的第一個 expect 改為 `{ draft: '', turns: [{ question: '現在去哪？', answer: { type: 'thinking' } }] }`；`closing drops…` 預期 `{ draft: '', turns: [] }`。新增（用 `chat` override 記錄每次的 `history` 參數）：
- `sends earlier answered turns as history`：問「A」→ settle → 問「B」；第 1 次 history `[]`，第 2 次 `[{ question: 'A', reply: '先去示範路 1 號。' }]`，`turns` 長度 2。
- `leaves failed turns out of the history`：第 1 題回 503，第 2 題的 history 是 `[]`，`turns[0].answer.type === 'failed'`。
- `sends at most the last 5 turns`：連問 7 題，第 7 次 history 長度 5，第一個是第 2 題。
- `asking again while thinking replaces the unanswered turn`：`ask('A')` 不等，馬上 `ask('B')` → settle → `turns.map(t => t.question)` 是 `['B']`，且 answer 是 `ready`。

- [ ] **Step 2: 跑測試確認失敗**：`cd web && npm test -- --run src/data/api.test.ts src/feature/stores.test.ts` → FAIL。

- [ ] **Step 3: 實作**（照 Interfaces）。檔頭註解「每次提問都是獨立的…」改成「網頁記住這段對話，送最近 5 輪給 `/chat`；回到問答首頁就清掉，也不存在瀏覽器。」

- [ ] **Step 4: 跑測試** `npm test` → 型別錯誤會出在 `ChatScreens.tsx`（Task 4 才改）；這一步只確認上述兩個測試檔全過。

- [ ] **Step 5: Commit** `feat(web): keep the chat conversation and send recent turns`（Task 3、4 可合成一個 commit，若 Step 4 的型別錯誤讓 build 不過）。

### Task 4: 回答頁顯示整段對話

**Files:**
- Modify: `web/src/feature/chat/ChatScreens.tsx:137-170`
- Test: `web/src/App.test.tsx`

- [ ] **Step 1: 寫失敗測試**（`App.test.tsx`）

```tsx
it('the answer page keeps earlier turns so you can follow up', async () => {
  const { user, calls } = open('/chat')
  await user.click(screen.getByRole('button', { name: '現在出門，去哪一站比較來得及？' }))
  await screen.findByText('先去示範路 1 號。')
  await user.click(screen.getByRole('link', { name: '撰寫問題' }))
  await user.type(screen.getByLabelText('你的問題'), '那 19:30 呢{Enter}')
  expect(await screen.findByText('那 19:30 呢')).toBeTruthy()
  expect(screen.getByText('現在出門，去哪一站比較來得及？')).toBeTruthy()
  await waitFor(() => expect(screen.getAllByText('先去示範路 1 號。')).toHaveLength(2))
  expect(calls.filter((call) => call === 'chat')).toHaveLength(2)
})
```

- [ ] **Step 2: 跑測試確認失敗**：`npm test -- --run src/App.test.tsx` → FAIL。

- [ ] **Step 3: 實作**
  - `ChatAnswerScreen`：`turns` 為空 → `<Navigate to="/chat" replace />`；每輪畫 `<p className="question">` + `GarbageGo` 標籤 + `<div className="answer">`（thinking／failed／ready，沿用現有元件）；`aria-live="polite"` 只放最後一輪。
  - 新的一輪出現時（`turns.length` 改變）把最後一輪的問題捲進畫面：`ref.current?.scrollIntoView?.({ block: 'start' })`（jsdom 沒有 `scrollIntoView`，要用 `?.`）。
  - 最後一輪是 `thinking` 時不顯示 AskBar（跟現在一樣）。
  - 撰寫頁那句改成（照抄）：「AI 會參考這段對話最近 5 輪；回到問答首頁就會清掉。請不要輸入個人資料。」

- [ ] **Step 4: 跑全部網頁檢查**：`npm test`、`npm run build` → 全過（65 + 新增 6 = 71）、build 成功。

- [ ] **Step 5: Commit** `feat(web): show the whole conversation on the answer page`

### Task 5: 文件與實測

**Files:**
- Modify: `docs/specs/2026-12-08-chat-design.md` §2「不做：記得前面的對話」→ 改寫為已由 `2026-12-18-chat-history-design.md` 取代（後端仍不存）；§6 提示詞清單同步 Task 2。
- Modify: `docs/architecture/api-reference.md`（`/chat` request 加 `history` 欄位表）
- Modify: `docs/architecture/app-integration.md`（若有寫「一問一答」或 `/chat` body，補 `history`，註明 Android 可不送）
- Modify: `DESIGN.md` LLM Agent 列、Web UI 列（測試數、對話紀錄）；**只 stage 自己的 hunk**
- Modify: `docs/specs/2026-12-18-chat-history-design.md` 狀態 → `Implemented / Unverified`，加 §7 實作結果

- [ ] **Step 1: 改文件**，`grep -n "一問一答\|不記得上一題\|看不到上一句" -r docs web/src backend/app` 確認沒有漏掉的舊說法（`docs/plans/` 與舊 spec 的歷史紀錄不改）。
- [ ] **Step 2: 重建 api 與 web 容器**：`docker compose up -d --build api` 與 `docker compose --profile web up -d --build web`，`curl -s http://127.0.0.1:8088/api/health` → `"status":"ok"`。
- [ ] **Step 3: 真的 Claude 實測（先問使用者同意，會花額度）**：同一段對話送「今天晚上 7 點要倒垃圾」→ 帶第一輪 history 送「出發」。Expected：第二句 `tool_results` 有 `recommend_stops` 且 `input.depart` 是 `19:00`。結果寫進 spec §7。沒有同意就跳過，spec 標明未實測。
- [ ] **Step 4: Commit**（只加本次的檔案與 DESIGN.md 自己的 hunk）`docs(chat): document conversation history`
