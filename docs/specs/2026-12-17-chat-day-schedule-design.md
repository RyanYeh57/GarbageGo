# AI 助理查別天（`day_schedule` 工具）設計

> **日期：** 2026-12-17
> **狀態：** 已實作（2026-12-17，Implemented / Unverified：只有 Mock Claude 測試；真的 Claude 會不會選對工具、算對日期還沒驗證）；計畫：`docs/plans/2026-12-17-chat-day-schedule.md`
> **對應：** `docs/specs/2026-12-08-chat-design.md` §5、§6、§7；`docs/specs/2026-12-07-eta-design.md`

## 1. 要做什麼、為什麼

使用者在 `/chat` 問「上週二垃圾車幾點來？」「明天幾點來？」時，現在答不出來。原因是兩個工具都沒有日期輸入，日期一律是請求的 `at`（預設現在）（`backend/app/modules/agent/tools.py:30-32`、`:78`）。

為什麼要做：**給一般使用者**看過去垃圾車的資訊，也能先看未來幾天大概幾點來。

做法：新增一個工具 `day_schedule`，讓 Claude 從對話判斷日期。後端回傳附近收運點那一天幾點到，**每一站分開標示**：

- 是 GPS 實際紀錄 → 標「實際」
- 不是 → 標「推測」

## 2. 目標 / 不做 / 絕對不行

| 類別 | 內容 |
|---|---|
| 目標 | Claude 能查 2026-10-05 到「今天 + 7 天」之間的任何一天 |
| 目標 | 過去某站有到站紀錄 → 給實際時間；沒有 → 給推測時間，並說明是推測 |
| 目標 | 未來 → 一律給推測時間，並說明是推測 |
| 目標 | 回傳寫出用的是哪一天、星期幾，App 跟使用者都看得出 Claude 有沒有算錯日期 |
| 不做 | 過去或未來的「去哪裡倒」推薦。推薦還是只有今天（`recommend_stops`） |
| 不做 | 改 `recommend_stops`、`nearby_stops`，以及它們背後的 `recommendation`、`eta` 現有函式 |
| 不做 | 新的 REST API（App 從 `/chat` 的 `tool_results` 拿資料） |
| 不做 | 補抓過去沒抓到的 GPS |
| 絕對不行 | 推測的時間說成實際紀錄 |
| 絕對不行 | Claude 自己填座標；查詢的「現在」仍由後端帶入 |
| 絕對不行 | 把座標送給 Claude（沿用 `strip_coords`） |

## 3. 方案（使用者 2026-12-17 選 1）

| 方案 | 做法 | 取捨 |
|---|---|---|
| **1. 新增工具 `day_schedule`（選這個）** | 新工具專門查某一天；舊工具不動 | 今天的推薦與 catch-rate 評估（PR #27）完全不受影響；好單獨測試 |
| 2. 舊工具加 `date` | `nearby_stops`、`recommend_stops` 加日期 | 舊格式要加欄位，前端要改；會碰到推薦與評估，風險較高 |
| 3. 只讓前端帶 `at` | 前端放日期選擇器 | 不用改後端；但使用者打「明天」Claude 聽不懂。使用者選了要聽得懂 |

## 4. 工具 `day_schedule`

### 4.1 輸入

| 欄位 | 必填 | 規則 |
|---|---|---|
| `date` | 是 | `YYYY-MM-DD`，臺北日期 |
| `radius_m` | 否 | 100～1000，預設 500（同 `nearby_stops`） |

輸入檢查失敗 → 回 `is_error` 工具結果，讓 Claude 修正（同 chat 設計 §5）：

- 格式錯
- 早於 `day_schedule_earliest`（2026-10-05）
- 晚於 `at` 的臺北日期 + `day_schedule_future_days`（7）

錯誤訊息要寫出可查範圍，讓 Claude 能轉告使用者。

### 4.2 後端做什麼

設 `day` = 輸入日期，`now` = `/chat` 請求的 `at`（後端帶入）。

1. `day` 是國定假日 → 回 `message`（同 `HOLIDAY_MESSAGE` 的意思），`stops` 空的。
2. 用 `gis.find_nearby_stops(at = day 的 00:00 臺北, limit=None)` 找附近的點，先只留**那天有一般垃圾時段**的，再取最近 10 個（同 `NEARBY_LIMIT`）。一個都沒有 → 回 `message`「附近 N 公尺內那天沒有收一般垃圾的點」。
3. 呼叫新的 `eta.service.day_arrivals(session, stop_ids, day, now)`，每站得到一個 `DayArrival`。規則依 `day` 跟 `now` 臺北日期的關係分三種：

**先套用到每一天的規則（審查後補，2026-12-17）**：常繞回來的站（`habit_stops`），紀錄比表定開始早超過 `habit_hold_min`（10 分），**而且**那台車當天的 GPS 沒有涵蓋到時段結束 + `arrival_pass_after_min`（45 分）→ 這筆**不是**收運的證據，標 `seen`，給 `seen_at`。原因：worker 只重算今天，車提早路過後 worker 剛好停掉，那天就只留這一筆「路過」，之後也不會再更正。GPS 有涵蓋到時段之後、車沒再回來 → 提早那次就是收運，標 `actual`。這跟 `_held` 同一套規則，只是把 `now` 換成那台車當天最後的 GPS 時間（`eta/service.py` 的 `_early_habit_pass`；`2026-12-08-eta-maybe-passed-design.md` §5.2）。

**過去（`day` < 今天）**：

- 有非 `seen` 的 `stop_arrivals`（`service_date = day`）→ `actual`，取**最早**的 `arrived_at`。
- 只有 `seen` 的紀錄 → `seen`。
- 沒有紀錄 → `estimated`：`historical_baselines(ids, day, before = day)`，不夠筆數改用 `schedule_baseline`。給 `eta`、`eta_low`、`eta_high`、`method`。

**今天（純粹查詢，使用者 2026-12-17 決定）**：只回報到 `now` 為止已經發生的事，**不推測**。

- 有 `evidence_at <= now` 的非 `seen` 紀錄 → `actual`，取最早的 `arrived_at`。
- 只有 `seen` 的紀錄 → `seen`。意思是「看到車經過，不確定是不是收運那次，可能還會再來」，跟 `nearby_stops` 的 `maybe_passed` 一致。
- 沒有紀錄 → `none`。意思是「今天到現在還沒有紀錄」；幾點會來由 `nearby_stops` 回答（見 §5）。
- 另外回傳 `latest_gps_at`（`now` 以前最新的 GPS 時間，任何車）與 `gps_stale`（沒有 GPS，或比 `now` 舊超過 `live_gps_max_age_min` 15 分）。讓 `none` 分得出「車還沒來」和「worker 停了、沒收到資料」。

**未來（`day` > 今天）**：一律 `estimated`，`before = now 的日期`。

SQL 放在 `eta` 模組。`agent` 只呼叫 service，不寫 SQL（`backend-architecture.md` §3）。

### 4.3 回傳（`tool_results[].result`）

```json
{
  "date": "2026-12-08",
  "weekday": 2,
  "relation": "past",
  "message": null,
  "latest_gps_at": null,
  "gps_stale": null,
  "stops": [
    {"stop": {"id": 1, "address": "...", "lat": 24.1, "lon": 120.6, "today_slots": [...], "distance_m": 120, "...": "..."},
     "arrival": {"source": "actual", "arrived_at": "2026-12-08T19:12:00+08:00"}},
    {"stop": {"...": "..."},
     "arrival": {"source": "estimated", "eta": "2026-12-08T19:20:00+08:00",
                 "eta_low": "...", "eta_high": "...", "method": "historical_avg"}}
  ]
}
```

| 欄位 | 說明 |
|---|---|
| `date`、`weekday` | 實際查的日期與星期（ISO：1＝週一） |
| `relation` | `past` / `today` / `future`，以 `now` 的臺北日期比較 |
| `latest_gps_at`、`gps_stale` | 只有 `today` 才有值，其他是 `null`（§4.2） |
| `stop` | 沿用 `StopCandidate`。`today_slots` 在這裡代表**那一天**的時段（沿用欄位名，不改格式） |
| `arrival.source` | `actual`（GPS 紀錄）、`estimated`（推測，只出現在過去與未來）、`seen`（看到經過，不確定是不是收運那次；過去或今天）、`none`（今天還沒有紀錄） |
| `arrival.arrived_at` | 只有 `actual` 才有 |
| `arrival.seen_at` | 只有 `seen` 才有 |
| `arrival.eta`、`eta_low`、`eta_high`、`method` | 只有 `estimated` 才有；`method` 是 `historical_avg`（依過去紀錄）或 `schedule`（只有表定時間） |

交給 Claude 前照舊拿掉 `lat`、`lon`。App 拿到完整資料。

## 5. 系統提示要加的意思

確切字句留給實作者：

- 使用者問今天以外的日子，或問「今天已經來過了嗎、幾點來的」→ 用 `day_schedule`。「現在去哪裡倒」「還沒來的車幾點到」→ 照舊用 `recommend_stops` / `nearby_stops`。
- 「昨天」「上週二」「明天」這類說法，用訊息開頭的「現在時間」換算成 `YYYY-MM-DD`。
- `source = actual` → 說「GPS 紀錄幾點到」；`source = estimated` → 一定要說是**推測**，並說依據（過去紀錄或只有表定時間）。
- `source = seen` → 說「幾點看到車經過，但不確定是不是收運那次，可能還會再來」，不要說成已經收過。
- `source = none` → 說「今天到現在還沒有紀錄」；使用者想知道幾點會來，改用 `nearby_stops`。
- 今天 `gps_stale = true` → 說「GPS 資料只到 `latest_gps_at`」，不要讓人以為車一定還沒來。
- 日期超出範圍 → 照錯誤訊息告訴使用者能查哪幾天。

現有兩個工具的說明（「今天」）不改。

## 6. 設定（`backend/app/core/config.py`）

| 設定 | 預設 | 說明 |
|---|---|---|
| `day_schedule_earliest` | `2026-10-05` | 最早有到站紀錄的日子（2026-12-17 查 DB） |
| `day_schedule_future_days` | 7 | 再遠的推測不可靠（假日、班表變動） |

## 7. 程式放哪

| 檔案 | 內容 |
|---|---|
| `backend/app/modules/eta/service.py` | 新增 `day_arrivals()`（不動 `estimate_many`） |
| `backend/app/api/schemas.py` | 新增 `DayArrival`（`source`、`arrived_at`、`eta`、`eta_low`、`eta_high`、`method`） |
| `backend/app/modules/agent/tools.py` | `TOOLS` 加 `day_schedule`；`_DayScheduleArgs`；`run_tool` 加分支 |
| `backend/app/modules/agent/service.py` | 系統提示加 §5 |
| `backend/app/core/config.py` | §6 的設定 |

## 8. 測試

| 測試 | 怎麼測 |
|---|---|
| `day_arrivals` 過去／未來 | DB 測試：有紀錄 → actual，取最早；無紀錄有歷史 → historical_avg；無歷史 → schedule；推測不用 `day` 當天之後的資料 |
| `day_arrivals` 今天 | `evidence_at > now` 不算；held 紀錄 → seen；非 held → actual；沒紀錄 → none；今天**從不**出現 estimated |
| 工具輸入 | 格式錯、早於 10-05、超過 +7 天、`radius_m` 越界 → `ToolError`，訊息含可查範圍 |
| 工具結果 | 國定假日 → `message`；那天沒時段的站不列入；`relation` 正確；給 Claude 的內容沒有 `lat`/`lon` |
| 既有行為 | 現有 chat、recommendation、eta 測試全綠（證明沒動到） |

全部用假 Claude。Mock 測試只證明程式邏輯，不代表真的 Claude 會選對工具或算對日期。

## 9. 已知限制

- **資料缺口**：2026-11-20～12-10 沒有到站紀錄；12-11 之後只有 worker 有開的時段才有。這些日子大多會是「推測」。
- **「實際」也是從 GPS 推出來的**：`stop_arrivals` 是 GPS 軌跡在 100 公尺內經過的判定，不是人工確認。
- **日期換算靠 Claude**：Claude 可能把「上週二」算錯。回傳的 `date`、`weekday` 讓 App 和使用者看得出來，但擋不住。
- **2027 國定假日還沒列**（`config.py:44`）：2026-12-25 之後，查到 2027-01-01 會被當成一般日推測。
- 推測用的是那天以前 8 週、同一個星期幾的紀錄（`history_weeks`）。10 月初的日子前面沒紀錄，只能用表定時間。

## 10. 留給實作者決定

- 工具說明與系統提示的確切字句。
- `DayArrival` 用一個 model 加選填欄位，還是依 `source` 分成多個 model。
- 測試資料細節。

## 11. 設計時的判斷（審稿後補）

| 判斷 | 由誰 | 理由 |
|---|---|---|
| 先篩那天有時段的站，再取 10 個（`limit=None`） | Claude | 避免最近的點那天不收，把有收的點擠掉 |
| 今天只回報已發生的事，不推測 | 使用者 | 純粹查詢；今天幾點會來交給 `nearby_stops`，兩個工具不打架 |
| 今天的 held 紀錄標 `seen`，不標 `actual` | Claude | 沿用 maybe-passed 設計，不把可能只是路過說成實際 |
| ~~過去的日子不做 held 判斷~~ → **改成：每一天都判斷，看那台車的 GPS 有沒有涵蓋到時段結束 + 45 分** | Claude（審查後改，2026-12-17） | 原本以為過去的紀錄是最終的。審查發現：worker 只重算今天，worker 在車提早路過後停掉，那一筆就永遠留著。第一版改成「一律標 `seen`」，用真資料跑 2026-11-02 時，10 站有 5 站變成 `seen`，太保守；改成看 GPS 涵蓋時間後是 9 站 `actual`、1 站 `estimated` |
| 今天加回 `latest_gps_at`、`gps_stale` | Claude（審查後加，2026-12-17） | `none` 原本分不出「車還沒來」和「沒收到資料」（`AGENTS.md` §9.2 要保留資料更新時間） |

## 12. 實作結果（2026-12-17）

| 檔案 | 改了什麼 |
|---|---|
| `backend/app/core/config.py` | `day_schedule_earliest`、`day_schedule_future_days` |
| `backend/app/api/schemas.py` | `ArrivalSource`、`DayArrival`（一個 model，欄位依 `source` 選填） |
| `backend/app/modules/eta/service.py` | `day_relation()`、`day_arrivals()`、`latest_gps_at()`；從 `_held` 抽出 `_early_habit_pass()`（`_held` 行為不變）；重用 `TODAY_SQL`、`habit_stops`、`historical_baselines`、`schedule_baseline`，`estimate_many` 沒動 |
| `backend/app/modules/agent/tools.py` | `day_schedule` 工具、`parse_day()`、`_day_schedule()` |
| `backend/app/modules/agent/service.py` | 系統提示加 §5 的規則 |
| `backend/tests/eta/test_day_arrivals.py`、`backend/tests/agent/test_tools.py`、`test_service.py` | 新測試；全套 pytest 351 passed |

跟設計不同的地方：

- 今天同一站**同時**有 `seen` 和非 `seen` 紀錄（例如兩台車）時，給 `actual`（取非 `seen` 的最早一筆）。設計沒寫到這個情況，這樣做跟 `estimate_many` 判 `passed` 一致。
- 審查（2026-12-17）後改了 2 處，已寫進 §4.2、§4.3、§11：提早路過的判斷改成每一天都做（看 GPS 涵蓋時間）；今天加回 `latest_gps_at`、`gps_stale`。
- 本機開發 DB 實跑（2026-12-17，直接呼叫工具、沒經過 Claude）：2026-11-02 → 9 `actual`、1 `estimated`；2026-12-01（沒到站紀錄）→ 10 `estimated`；今天 → 10 `none`，`gps_stale = false`；2026-12-21 → 10 `estimated`；2026-12-25 與 2026-10-04 → 超出範圍錯誤。
