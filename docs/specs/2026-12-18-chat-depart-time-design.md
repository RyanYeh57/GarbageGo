# /chat：「幾點出發」與時間說不清楚時反問

- 日期：2026-12-18
- 狀態：Implemented / Unverified（使用者 2026-12-18 確認設計；真的 Claude 會不會反問、選對 `depart`／`deadline` 未驗證）
- 分支：`feat/chat-depart-time`（疊在 `feat/chat-day-schedule` / PR #32 上，兩邊都改 `SYSTEM_PROMPT` 與 `agent/tools.py`）
- 相關：`2026-12-08-chat-design.md` §5、`2026-12-08-recommendation-design.md` §4–§5、`2026-12-17-chat-day-schedule-design.md`

## 1. 為什麼要做

使用者說「今天晚上 7 點要倒垃圾」，有兩種意思：

| 意思 | 該怎麼查 |
|---|---|
| 7 點**出發**（7 點後才有空） | 找 7 點後才來、走得到的點 |
| 7 點**前倒完** | 現在的 `deadline`，已經有 |

現況（2026-12-18 本機實測，中華路一段143號 附近，09:14）：

- 工具只有 `deadline`。Claude 會填 `deadline="19:00"`，推薦 **15:13** 來的點，對「7 點出發」的人是錯的。
- 其實 270 m 外的台灣大道一段433號 **19:02** 有車；1000 m 內有 105 個點 19:00 後才來。
- `/chat` 一次只有一句話，沒有對話紀錄（`ChatRequest` 只有 `message`、`lat`、`lon`、`at`）。

## 2. 目標 / 非目標

**目標**

1. 時間說不清楚時，Claude **不查、先反問**，並給兩句完整的話讓使用者照著回。
2. `recommend_stops` 加「今天幾點出發」，後端算出那時出發還趕得上的點。

**非目標**

- 不加對話紀錄（使用者 2026-12-18 選了方案 1，不改 `/chat` 對外格式）。
- 不改 `GET /recommendations` 的對外參數（只改 service 函式，預設行為不變）。
- 不支援「明天 7 點出發」這種今天以外的出發時間。
- 不在 `ChatResponse` 加按鈕欄位。前端想做成按鈕，之後再加，另開需求。

**反目標（做了反而壞）**

- Claude 自己比 ETA、自己挑點。時間比較一律在後端（AGENTS.md §9.1）。
- 意思不清楚時，Claude 自己猜一個意思就查。

## 3. 方案（使用者 2026-12-18 選 1）

| 方案 | 做法 | 結果 |
|---|---|---|
| **1. 反問附完整句子＋`depart`（選這個）** | 反問時給「今天 19:00 出發去倒」「今天 19:00 前要倒完」；`recommend_stops` 加 `depart` | 不改對外 API |
| 2. `/chat` 加 `history` | `ChatRequest` 加對話紀錄 | 改對外 API，前端要跟著改 |
| 只改 prompt | Claude 說「目前只能查 X 點前的」 | 使用者拿不到答案，不採用 |

## 4. 設計

### 4.1 `recommend_stops` 新參數 `depart`

```json
"depart": {
  "type": "string",
  "description": "使用者說今天幾點才出發（幾點才有空、幾點才出門）時才填，24 小時制 HH:MM，例如 19:00。"
}
```

- 格式同 `deadline`：`HH:MM`，當天臺北時間，沿用 `parse_deadline` 的檢查（錯了回 `ToolError`）。
- 可以和 `deadline` 一起用：「19:00 出發，20:00 前要倒完」。

### 4.2 後端算法（`recommendation.recommend` 加 `depart: datetime | None = None`）

只換一件事：算「來不來得及」的起點。

```
start = max(at, depart)    # depart 是 None → start = at，跟現在一模一樣
slack = eta_low − start − 走路時間 − 緩衝(recommend_buffer_s)
```

`start` 取代下面 3 個地方原本的 `at`：

1. 先篩掉「走 0 秒都來不及」的點（`open_stops`）。早來的點先被篩掉，後面比較遠、時間剛好的點才擠得進 `recommend_max_walk_targets`（10 個）。
2. `assess` 的 slack 和 feasible。
3. `reason_text` 的「到了大約等幾分鐘」。

不變的部分：

- ETA 仍用 `at`（現在）估。已經過了（`passed`、`maybe_passed`）的點本來就不推薦。
- 排序、風險、`deadline` 判斷都照舊。
- 回傳的 `at` 仍是現在時間。

**`depart` 比現在早**（例如 20:00 才說「19:00 出發」）：當作現在出發，不報錯（`max`）。Claude 用 prompt 規則提醒使用者。— Claude 的決定，理由：使用者 19:00:30 說「7 點出發」不該報錯。

### 4.3 Prompt 規則（加進 `SYSTEM_PROMPT`）

1. 使用者只說一個時間要倒垃圾，沒說是出發還是倒完（例如「晚上 7 點要倒垃圾」「7 點倒」）→ **不要呼叫工具**，反問一句，並給兩句可以照著回的話：「今天 19:00 出發去倒」或「今天 19:00 前要倒完」（時間換成使用者說的）。
2. 說「幾點出發／幾點才有空／幾點才出門／下班幾點」→ `recommend_stops` 填 `depart`。說「幾點前要倒完／最晚幾點」→ 填 `deadline`。
3. 出發時間是今天以外的日子 → 說只能幫今天找出發後的點，其他日子可以查那天的時間表（`day_schedule`）。
4. 出發時間比現在早 → 說「這個時間已經過了，以下是現在出發的結果」。

### 4.4 驗收

| # | 情境 | 預期 |
|---|---|---|
| A1 | 近的點 15:13 來、遠一點的點 19:30 來，`depart=19:00` | 推薦遠的那個，近的不出現 |
| A2 | 同上，不給 `depart` | 跟現在一樣（推薦近的） |
| A3 | `depart` 比現在早 | 結果跟不給一樣 |
| A4 | `depart=19:00`、`deadline=20:00`，有 19:30 和 20:30 的點 | 只推薦 19:30 |
| A5 | `depart` 後附近沒車 | `NONE_FEASIBLE_MESSAGE` |
| A6 | `depart="7pm"` | `ToolError`，格式錯誤 |
| A7 | 等待時間 reason 從出發時間算 | 19:00 出發、走 5 分、車 19:30 → 「大約等 25 分鐘」 |
| A8 | `SYSTEM_PROMPT` 有反問規則與兩句範例 | 單元測試檢查關鍵字 |
| A9 | 本機真資料：中華路一段143號，`depart=19:00` | ~~推薦 19:00 後才來的點（預期台灣大道一段 433 號附近）~~ 實作後更正，見 §7 |

Claude 會不會真的反問、會不會選對 `depart` / `deadline`：只用 Mock 測不到，標 **Unverified**。

## 5. 要改的檔案

| 檔案 | 改什麼 |
|---|---|
| `backend/app/modules/recommendation/service.py` | `recommend(..., depart=None)`，`start` 取代 3 處 `at` |
| `backend/app/modules/agent/tools.py` | `recommend_stops` 加 `depart`；`_RecommendArgs` 加欄位 |
| `backend/app/modules/agent/service.py` | `SYSTEM_PROMPT` 加 §4.3 規則 |
| tests | recommendation、agent tools、agent service |
| `docs/specs/2026-12-08-chat-design.md` §5、`docs/architecture/api-reference.md`、`DESIGN.md` | 同步工具說明與狀態 |

## 6. 留給實作的人

- `parse_deadline` 要不要改名（例如 `parse_hhmm`）：可以，兩邊都用它就好。
- 測試資料怎麼造：照 `tests/recommendation/` 既有的方式。

## 7. 實作結果（2026-12-18）

| 項目 | 結果 |
|---|---|
| 程式 | `recommendation/service.py` `recommend(..., depart=None)`（最後一個參數，不動 `GET /recommendations` 的位置參數）；`agent/tools.py` `parse_deadline` 改名 `parse_hhmm(text, at, field)`，`recommend_stops` 加 `depart`；`agent/service.py` `SYSTEM_PROMPT` 加 §4.3 四條規則 |
| 測試 | 新增 17 個（recommendation 10、agent 7）；全套 pytest 368 passed |
| A1–A8 | 單元測試通過 |
| A9 | 本機開發 DB，中華路一段143號，現在 11:02（直接呼叫工具，沒經過 Claude）：`depart=19:00` → 沒有可行的點（審查前是 `NONE_FEASIBLE_MESSAGE`，審查後改成下方新訊息）；`depart=18:50` → 中山路359號（ETA 19:10，最早 19:01，走 3 分）＋2 個備案；`depart=18:55` → 同一點，slack 7 秒；不給 `depart` → 中華路一段143號（15:13），跟原本一樣 |
| 審查後修正 | ① 有比現在晚的 `depart` 卻都來不及時，訊息改成「`{HH:MM}` 出發，附近 `{radius_m}` 公尺內沒有確定趕得上的收運點。」（原本的「目前」會讓人以為是現在）。`depart` 比現在早或沒給時，訊息不變。② 反問規則加「只限今天」：「明天 7 點要倒」不會反問出「今天 19:00…」 |

**A9 跟原本預期不同的原因**：500 m 內 19:00 後才來的車，`eta_low`（最早可能到的時間）是 19:01–19:04。規則是「走到之後還要比 `eta_low` 早 3 分鐘」，所以 19:00 整出發算來不及。這跟「現在出發」用的是同一套保守規則（§4.2：判斷照舊）。原本預期的 433 號 19:02 是 09:14 在 1000 m 內看 `eta`、沒看 `eta_low` 得到的，寫錯了。

**已知影響**：使用者剛好在某班車表定時間出發時，會聽到「沒有確定趕得上的點」，雖然 10 分鐘內就有車。之後如果要改善（例如沒有可行的點時，附上「提早幾分鐘出發就有」），另開需求。
