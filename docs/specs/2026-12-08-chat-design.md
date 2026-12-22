# AI 助理（`POST /chat`）設計

> **日期：** 2026-12-08
> **狀態：** 已實作（2026-12-08，Implemented / Unverified：Mock 測試通過；2026-12-16 第一次用真的 Key 在正式後端問 1 題，3.2 秒回答、沒有編造站點；當時正式後端沒有收運點，有資料時的回答還沒測過）；計畫：`docs/plans/2026-12-08-chat-implementation.md`
> **對應：** `docs/architecture/api-reference.md` §2.7；`docs/architecture/backend-architecture.md` §3、§5、§6；`docs/architecture/p1-tech-selection.md` D4；工作清單 E2、E3

## 1. 要做什麼、為什麼

使用者在 App 打字問問題（例如「我現在去哪裡倒垃圾？」），後端請 Claude 回答。Claude 要先用工具查後端的真實資料，再用白話回答。

為什麼：有些人不想看列表和地圖，只想問一句話。但答案裡的時間、地點、步行時間都必須來自後端的計算，不能讓 LLM 自己編（`AGENTS.md` §9.2）。

## 2. 目標 / 不做 / 絕對不行

| 類別 | 內容 |
|---|---|
| 目標 | 換掉 `fixtures.chat()`，API 格式（`ChatRequest`、`ChatResponse`）**不改** |
| 目標 | Claude 只能透過 2 個工具拿資料，工具背後是已經寫好的 `recommendation`、`gis`、`eta` |
| 目標 | `tool_results` 回傳查過的資料，讓 App 能顯示依據 |
| 不做 | ~~記得前面的對話（一問一答，架構師決定 2026-12-08）~~ 2026-12-18 改：App 用選填 `history` 帶最近 5 輪，後端仍不存對話（`2026-12-18-chat-history-design.md`） |
| 不做 | RAG、清運規則問答 |
| 不做 | 串流回應（App 等整段回答） |
| 絕對不行 | Claude 自己填座標或時間 |
| 絕對不行 | 把使用者或收運點的座標送給 Claude |
| 絕對不行 | Log 記使用者的問題內容或座標（`AGENTS.md` §9.4） |
| 絕對不行 | API Key 寫進程式或提交到 Git |

## 3. 方案（已選 1）

| 方案 | 做法 | 取捨 |
|---|---|---|
| **1. 自己寫工具呼叫迴圈（選這個）** | 用 `client.messages.create` 自己跑「Claude 要查 → 後端查 → 交回結果」的來回 | 沒有 beta 依賴；好寫測試；可以限制輪數，也好收集 `tool_results` |
| 2. SDK 的 Tool Runner | `client.beta.messages.tool_runner` 幫忙跑來回 | 程式最少，但是 beta；比較難限制輪數、收集結果、寫測試 |

不考慮「每次固定先跑推薦，再請 Claude 寫字」：這樣回答不了「成功路24號幾點到？」這類問題，而且 D4 已經定了用 tool calling。

## 4. 流程

```text
1. 超過次數限制 → 429 rate_limited
2. 組訊息：使用者的問題 + 「現在時間：YYYY-MM-DD HH:MM（臺北）」
3. 呼叫 Claude（帶 2 個工具）
4. Claude 要用工具 → 後端執行（自動帶入使用者的 lat/lon/at）→ 結果交回 Claude → 回到 3
5. 已經跑了 3 輪工具還想查 → 再呼叫 1 次，但 tool_choice = none（只准回答，不准再查）
6. 取 Claude 的文字當 reply，連同 tool_results 回給 App
```

最多呼叫 Claude 4 次（3 輪工具 + 1 次收尾）。

## 5. 工具

工具的輸入**沒有** `lat`、`lon`、`at`。後端從 `/chat` 的請求自動帶入，Claude 想編也編不了。`day_schedule` 的 `date` 是唯一由 Claude 決定的日期，後端檢查範圍。

| 工具 | 輸入（都可省略） | 背後呼叫 | 交回 Claude 的內容 |
|---|---|---|---|
| `recommend_stops` | `deadline`：今天最晚幾點要倒完，`HH:MM`；`depart`：今天幾點才出發，`HH:MM`，比現在早當作現在（2026-12-18 加，`2026-12-18-chat-depart-time-design.md`） | `recommendation.recommend(session, lat, lon, at, deadline, depart=depart)` | `RecommendationResponse` |
| `nearby_stops` | `radius_m`：100～1000，預設 500 | `gis.find_nearby_stops` + `eta_service.estimate_many` | 直線最近的 10 個點，每個附 ETA；`today_slots` 有今天的表定時段，`kind` 是 `general` 或 `recycle`，問資源回收用這個（2026-12-19 起寫進工具說明） |
| `day_schedule`（2026-12-17 新增） | `date`（必填）、`radius_m` | `gis.find_nearby_stops` + `eta_service.day_arrivals` | 某一天最近 10 個點幾點到；見 `docs/specs/2026-12-17-chat-day-schedule-design.md` |

- `deadline` 用 `at` 那天的日期組成臺北時間。格式錯 → 回 `is_error` 的工具結果，讓 Claude 自己修正。
- `radius_m` 超出範圍或型別錯 → 同上。
- 不認得的工具名稱 → 同上。
- **交回 Claude 前，拿掉所有 `lat`、`lon` 欄位**（收運點座標離使用者很近，等於透露使用者位置）。App 拿到的 `tool_results` 保留完整資料。

## 6. 給 Claude 的固定指示（系統提示）

重點（確切字句留給實作者）：

- 用繁體中文，簡短回答，先講結論。每一句都要繁體，包括說明做不到的句子（2026-12-19 加：使用者要粗體時，Claude 用簡體解釋為什麼不能用）。光靠 prompt 擋不住，所以後端回傳前再用 OpenCC（`s2tw`）換掉只有簡體才用的字（Big5 沒有的字，加上「几」「么」）。不整段轉換：會把「中興里」改成「中興裡」；「里」「后」「台」這類繁體也用的字保持原樣，所以「里面」這種詞不會修（2026-12-22 加）。
- 回答裡不提「工具」、系統指示或這些規則，直接講查到的內容（2026-12-19 加：Claude 會照抄 prompt 寫出「依工具結果列出」）。
- 只用純文字，不用 Markdown（粗體、標題、表格、程式碼符號）：App 把回答當純文字顯示，`**` 和 `|` 會原樣露出來。分項一行一項，用「- 」或「1. 」開頭（2026-12-19 加）。使用者要粗體、表格時直接用純文字回答，不用解釋。Claude 有時還是會寫 `**`，所以後端回傳前再刪掉 `**`、反引號和行首的 `#` 標題符號，「- 」「1. 」分項保留（2026-12-19 加）。
- 問今天附近哪些點收資源回收：用 `nearby_stops` 的 `today_slots` 裡 `kind = recycle` 的時段，說是「表定」；`eta` 是垃圾車的估計，不說成資源回收車幾點到。`recommend_stops`、`day_schedule` 只算一般垃圾，問別天或「去哪倒回收來得及」就說目前只能查今天的表定時段（2026-12-19 加：原本工具說明都寫「一般垃圾」，Claude 先說查不到資源回收，下一輪看到資料又改口）。
- 時間、地點、步行時間、距離**只能用工具查到的**。沒查到就說「目前沒有資料」，不要猜。
- ETA 是估計值。資料是表定、歷史或過期 GPS 時，要說出來。
- 推薦結果有 `message`（例如國定假日、附近沒有可行的點）時，照它的意思說。
- 用 `recommend_stops` 回答時先講 `primary`：App 的標題和「查看步行路線」「查看站點與時間」都指向它。`alternatives` 放後面當備案，每個只講步行時間和 ETA，不自己下「比較早到」這類比較，也不說成最好的選擇（2026-12-19 加：Claude 曾主推備案，跟畫面對不起來；prompt 裡放過「不想等那麼久，也可以去某某」的範例，結果 Claude 把較晚的車說成較早，已拿掉）。
- 不要說出座標。
- 工具只能查使用者現在的位置附近。問別的地方（例如「逢甲大學附近」），說只能查現在所在位置附近，不要拿現在位置的結果回答（2026-12-18 加）。
- 不要答應工具做不到的事（地址查詢、改範圍）；使用者說的跟工具結果不一樣時先講出來（2026-12-18 加，真的 Claude 測試後補）。
- 看得到 App 帶來的最近幾輪對話，照前面的對話理解「那 19:30 呢」「出發」；但時間、ETA、地址、步行時間、距離一律這一輪重新用工具查，不沿用前面回答裡的數字（2026-12-18 改，取代原本「不要問『要不要我…？』／沒有對話紀錄」那條，見 `2026-12-18-chat-history-design.md`）。
- 「趕得上」只用走路算（走到收運點要比車最早可能到的時間早 3 分鐘）；用 `recommend_stops` 回答時要說「以走路計算」，使用者說騎車、開車時說只能用走路算（2026-12-18 加；後端沒有交通工具參數）。
- 沒有趕得上的點時不准自己建議出發時間，只照 `recommend_stops` message 裡的「最晚幾點出發」講（2026-12-18 加，見 `2026-12-18-latest-depart-design.md`）。也不給「早點出門」「改去別處」這類空泛建議，說完沒有趕得上的車就好（2026-12-19 加）。
- 跟倒垃圾無關的問題，說明只能回答倒垃圾相關的事。
- 後來加的規則：`day_schedule` 的用語見 `2026-12-17-chat-day-schedule-design.md`；`depart` 與反問見 `2026-12-18-chat-depart-time-design.md` §4.3。確切字句以 `backend/app/modules/agent/service.py` 的 `SYSTEM_PROMPT` 為準。

## 7. `tool_results` 格式

```json
[{"tool": "recommend_stops", "input": {"deadline": "19:00"}, "result": {"at": "...", "primary": {...}, "alternatives": [], "message": null}}]
```

- `result` 是完整資料（含座標），格式同對應的 API。
- 工具出錯時：`{"tool": ..., "input": ..., "error": "錯誤說明"}`。

## 8. 設定（`backend/app/core/config.py`）

| 設定 | 預設 | 說明 |
|---|---|---|
| `anthropic_api_key` | 空 | 讀 `.env` 的 `ANTHROPIC_API_KEY`。空的時候 SDK 自己找（環境變數或 `ant auth login`） |
| `chat_model` | `claude-haiku-5-5` | D4 已定；換模型只改這裡 |
| `chat_effort` | `low` | 聊天要快又省 |
| `chat_max_tokens` | 4096 | 思考也算在內，不能太小 |
| `chat_max_tool_rounds` | 3 | |
| `chat_timeout_s` | 15 | 每次呼叫 Claude |
| `chat_max_retries` | 1 | SDK 自動重試次數 |
| `chat_rate_limit_per_min` | 10 | 全站共用（`backend-architecture.md` §5） |

`.env.example` 只加 `ANTHROPIC_API_KEY=` 這個名稱。

## 9. 錯誤處理

| 情況 | 回什麼 |
|---|---|
| 1 分鐘內已經 10 次 | `429`，`code = rate_limited` |
| 沒有 Key、Claude 連不上、逾時、回錯誤 | `503`，`code = chat_unavailable`；`/recommendations` 不受影響 |
| Claude 拒答（`stop_reason = refusal`） | `200`，`reply` = 「這個問題我沒辦法回答。」 |
| 回答被 `max_tokens` 截斷（不管有沒有文字；有文字也只是半句，可能是半個時間） | `503`，`code = chat_unavailable` |
| 工具自己出錯（資料庫錯誤） | `500`（跟其他 API 一樣） |

次數限制：記錄在記憶體裡（單一 process）。輸入格式錯（422）不算次數。

## 10. Log

- 每次 `/chat` 只記：Claude 呼叫次數、用了哪些工具、input/output tokens、Claude 的 request id。
- 失敗只記錯誤類型和 HTTP 狀態碼。
- **不記**問題內容、回答內容、座標。

## 11. 程式放哪

| 檔案 | 內容 |
|---|---|
| `backend/app/modules/agent/tools.py`（新） | 工具定義、輸入檢查、執行、拿掉座標 |
| `backend/app/modules/agent/service.py`（新） | `chat()`：迴圈、系統提示、錯誤轉換、log |
| `backend/app/core/rate_limit.py`（新） | 每分鐘次數限制 |
| `backend/app/api/chat.py` | 改呼叫 `agent.chat()`；處理 429、503 |
| `backend/app/api/fixtures.py` | 刪掉（最後一個假資料） |
| `backend/app/core/config.py` | §8 的設定 |
| `backend/pyproject.toml` | 加 `anthropic`（架構師 2026-12-08 同意） |

`agent` 只呼叫 `recommendation`、`gis`、`eta` 的 service，不寫 SQL、不做計算（`backend-architecture.md` §3）。

## 12. 測試

| 測試 | 怎麼測 |
|---|---|
| 工具 | 不用 Claude：輸入檢查、`deadline` 轉時間、拿掉座標、錯誤結果 |
| 迴圈 | 假的 Claude client（照順序回預先寫好的回應）：直接回答、用 1 次工具、超過 3 輪後收尾、拒答、API 錯誤 → 503 |
| 不洩漏 | 檢查送給假 Claude 的內容：沒有使用者座標、沒有 `lat`/`lon` 欄位 |
| 次數限制 | 第 11 次回 429；過 60 秒後恢復（時間用參數傳入，不真的等） |
| API | `client_with_db` + 假 Claude：回應格式、429、503 |

全部用假的 Claude，不花錢。Mock 測試只證明程式邏輯。真的 Claude 等有 Key 後手動打 1 次（會花一點錢，先問架構師）。

## 13. 已知限制

- 使用者的問題原文會送給 Anthropic；使用者自己打地址進去時擋不住。
- 收運點的地址（不是座標）會送給 Claude，從地址還是猜得到大概的區域。
- 次數限制在記憶體裡：重開服務就歸零；開多個 worker 時各算各的。
- Claude Haiku 5.5 拒答時沒有伺服器端備援模型，只能回固定句。

## 14. 留給實作者決定

- 系統提示的確切字句（照 §6 的意思）。
- 工具說明（`description`）的確切字句。
- 測試資料細節。
