# ETA 設計：到點判斷、三種估計、評分

> **建立日期：** 2026-12-07
> **狀態：** 架構師核准（2026-12-07）
> **範圍：** 工作表 D1～D4（`docs/plans/2026-11-25-work-items.md`）＋ `GET /stops/{id}/eta` 換成真資料
> **相關：** `docs/architecture/backend-architecture.md` §4（ETA 結果格式、各狀態規則）、`DESIGN.md` §8.1（資料切分）、`docs/architecture/api-reference.md` §2.4、§3.2

## 1. 為什麼要做

使用者要知道「垃圾車大概幾點到這個點」，推薦（`/recommendations`）也要靠它判斷趕不趕得上。期末報告還要用客觀數字（MAE、RMSE）說明 ETA 準不準。

**成功的樣子：**

- `/stops/{id}/eta` 回真的估計，`status` 和 `method` 誠實反映用了什麼資料。
- 有一支評分程式，用測試段資料算出三種方法的 MAE、RMSE，數字可以直接放進報告。

**不做（v1）：**

- 資源回收車（v1 只管一般垃圾，`backend-architecture.md` §1）。
- 推算車子跑點的順序（84004 沒有順序資料）。
- 即時 GPS 收集 worker（工作表 A6，另外做）。本設計只提供「算某段時間的到點」的程式，worker 之後每 5 分鐘呼叫它就好。
- 機器學習模型。

**絕對不能發生（anti-goals）：**

- 用到 `at` 之後的資料（偷看未來）。包括同一天「之後才收到的 GPS」。
- 設計或調參數時看測試段（2026-11-07 以後）的資料。
- 把表定時間當成實際到達時間，或把過期 GPS 說成即時。

## 2. 現況（2026-12-07 查的）

| 項目 | 狀況 |
|---|---|
| `stop_arrivals` | 資料表已建，**0 筆** |
| `/stops/{id}/eta` | 回假資料（`backend/app/api/fixtures.py`） |
| GPS | 1,710,839 筆，2026-10-05～2026-11-19。開發段每 10 分鐘一筆，11-06 23:32 起每 5 分鐘 |
| 車牌對應 | 收運點的 373 個車牌中，358 個在 GPS 裡找得到 |

**開發段實測**（500 個點 × 5 個星期一，表定前後 1 小時內）：

| 指標 | 數字 |
|---|---|
| 有那台車 GPS 的「點×天」 | 76% |
| 車最近的一筆 GPS 離點多遠 | 中位數 99 m；50% ≤ 100 m、78% ≤ 200 m |
| 實際到達 − 表定（GPS ≤ 100 m 的） | P10 −13 分、中位數 +3 分、P90 +25 分（抽樣；正式校正後是 −16／+23 分，見 `docs/research/eta-arrivals.md`） |

84004 很多時段開始等於結束（例如 19:00～19:00）。

## 3. 考慮過的做法

### 3.1 怎麼判斷「車到了」（架構師選 B）

| 做法 | 取捨 |
|---|---|
| A 最近一筆：車最靠近的那筆 GPS 在門檻內，就用那筆的時間 | 簡單；但 10 分鐘一筆，估計只抓到約一半，很多點湊不滿歷史需要的 3 筆 |
| **B 補中間：** 兩筆 GPS 連成一段，收運點離這段夠近，就按比例推算經過的時間 | 抓得多、時間較準；假設車在兩筆之間走直線 |

### 3.2 有即時 GPS 時怎麼估（架構師選 B）

| 做法 | 取捨 |
|---|---|
| A 距離 ÷ 速度 | 不知道車的路線，距離近不代表快到；GPS 速度欄幾乎都是 0，不能用 |
| **B 今天遲到多少：** 看這台車今天已經經過的點比平常晚多少，把這個點的平常時間往後推 | 不需要順序；車今天還沒經過任何點時用不了，退回歷史或表定 |

### 3.3 什麼時候算「車已經過了」（架構師選 B）

| 做法 | 取捨 |
|---|---|
| A 原規則：有今天到點紀錄，或現在超過表定結束 | 時段常是一個時刻，車又常晚到，19:01 就判「過了」會誤判 |
| **B 有今天到點紀錄，或現在超過 `eta_high`** | 不會太早放棄；到點紀錄漏抓時，可能顯示「還沒到」但其實過了 |

這條**取代** `backend-architecture.md` §4 原本的 `passed` 規則，要同步改文件。

## 4. 設計

### 4.1 到點判斷（D1）

**輸入：** 一段日期範圍。**輸出：** 寫入 `stop_arrivals`。

1. 對每個有座標、不是 `suspect`、當天有一般垃圾時段的收運點，取它的車牌（`car_licence`）在「表定時段前 60 分鐘～後 90 分鐘」的 GPS，依時間排序。
2. 相鄰兩筆 GPS 連成一段。**兩筆相隔超過 15 分鐘的不連**（中間發生什麼不知道）。
3. 算收運點到每一段的最短距離，取最近的那段。距離 ≤ 門檻（起始值 100 m，用開發段調）才算到點。
4. 到點時間 = 前一筆時間 + 比例 ×（後一筆時間 − 前一筆時間）。比例 = 收運點投影到這段上的位置（0～1）。距離用 TWD97（EPSG:3826，單位公尺）算。
5. 寫入 `stop_arrivals`：`arrived_at` = 到點時間，`method = 'interpolated'`，**新增欄位 `evidence_at`** = 這段的後一筆 GPS 時間（見 4.5）。同一個（點、車、日期）只留一筆，重跑會覆蓋。

**要加 migration `0002`：** `stop_arrivals.evidence_at timestamptz NOT NULL`。已經有的資料先補 `arrived_at`，再設 NOT NULL（重跑回補會換成真正的 GPS 時間）。`0003` 加索引 `(service_date, car)`，給「今天某台車的到點」和整天重寫用。

**服務日期就是 `at` 的日期（我的決定）：** 表定一般垃圾時段最晚 21:28 開始、21:55 結束，加上 90 分鐘視窗也只到 23:25，沒有跨午夜的時段（2026-12-08 查本機資料）。所以半夜問的是「今天（新的一天）」的時段。如果之後出現跨午夜的時段，要改這條規則。

**執行方式：** 指令 `python -m app.modules.eta.arrivals --from 2026-10-05 --to 2026-11-19`，回補全部歷史。之後 worker 每 5 分鐘對「今天」呼叫同一個函式。

### 4.2 三種「平常時間」（baseline）

| 名稱 | `method` | 怎麼算 | 範圍 `eta_low`～`eta_high` |
|---|---|---|---|
| 表定 | `schedule` | 表定時段中點 | 表定開始 + P10 偏差 ～ 表定結束 + P90 偏差。偏差用開發段的「實際 − 表定」算，放設定檔（現在 −16 分、+23 分，開發段 100 m 偵測結果，見 `docs/research/eta-arrivals.md`） |
| 歷史 | `historical_avg` | 這個點**同一個星期幾**、最近 8 週的到點時間（只取時刻）平均。至少 3 筆（設定檔） | 那幾筆的最早～最晚 |

表定的範圍要加偏差，是因為很多時段開始＝結束，不加的話範圍是 0，`passed` 規則（4.4）會在表定時刻一過就判「過了」。

### 4.3 今天遲到修正（live）

條件：這個點的車在 `at` 前 15 分鐘內有 GPS。

1. 找這台車**今天**、`evidence_at ≤ at` 的到點紀錄，取最近 3 筆、而且是 60 分鐘內的。
2. 每筆算「遲到」= 實際到點 − 那個點的 baseline `eta`（有歷史用歷史，沒有用表定）。
3. 今天遲到 = 這幾筆的中位數。
4. 這個點的 ETA = 這個點的 baseline 加上今天遲到。`eta_low`、`eta_high` 也一起平移。`method = 'delay_shift'`，`data_time` = 最新那筆 GPS 時間。
5. 算不出來（今天還沒有到點紀錄）→ 不算 `live`，退回 4.2。

`method = 'delay_shift'` 取代原文件的 `distance_speed`。`method` 是字串欄位，規格不用改，但 `api-reference.md` 要更新說明。

### 4.4 狀態判斷順序（`eta.estimate(stop_id, at)`）

| 順序 | 條件 | `status` |
|---|---|---|
| 1 | 今天是國定假日，或今天沒有一般垃圾時段 | `no_data` |
| 2 | 今天已有這個點的到點紀錄，且 `evidence_at ≤ at` | `passed` |
| 3 | 車 15 分鐘內有 GPS，且 4.3 算得出來；**如果 `at` > 平移後的 `eta_high`** → `passed` | `live` |
| 4 | 算出 baseline（有歷史用歷史，沒有用表定）；**如果 `at` > `eta_high`** | `passed` |
| 5 | 車今天有 GPS 但超過 15 分鐘 | `stale`（`method` 看用了哪個 baseline） |
| 6 | 有足夠歷史 | `historical` |
| 7 | 其他 | `schedule_only` |

`passed`、`no_data` 時 `eta`、`eta_low`、`eta_high` 都是空的，`scheduled_start`、`scheduled_end` 照填（`no_data` 除外）。
`data_time`：`live` 填用到的最新 GPS 時間；`stale` 填最後一筆 GPS 時間（讓使用者看到「GPS 停在幾點」）；其他填空。
沒座標、`suspect` 的點：API 回 404，和 `/stops/{id}` 一致。

**一次估多個點（我的決定）：** 推薦會一次估最多 50 個點。`service.py` 對外開 `estimate_many(session, stop_ids, at)`，一次查完；`estimate` 只是包一個點的版本。

### 4.5 不偷看未來

| 資料 | 規則 |
|---|---|
| 歷史到點 | `service_date < at 的日期`。評分時再加：只用開發段（`service_date < 2026-11-07`） |
| 今天的到點 | `evidence_at ≤ at`（補中間要用到「後一筆」GPS，那筆在 `at` 之後就不能用）。評分時更嚴：今天的到點只用 `at` 以前的 GPS **重新判斷**（`redetect_today`），因為回補表選的是「一整天最近的一次」，上線的 worker 在 `at` 當下只會看到更早那次（2026-12-07 最終審查發現） |
| GPS | `observed_at ≤ at` |
| 門檻、偏差等參數 | 只用開發段資料調 |

### 4.6 評分（D4）

指令 `python -m app.modules.eta.evaluate`，輸出一份 Markdown 表，存到 `docs/research/`。

1. **答案**：測試段（2026-11-07 以後）偵測到的每筆到點。
2. **問題時間**：每筆答案在到點前 10、30、60 分鐘各問一次。
3. 三種方法各自回答：只用表定、表定＋歷史、全部（含今天遲到修正）。`estimate` 用參數關掉歷史或即時。今天的到點每題都用問題時間以前的 GPS 重新判斷（見 §4.5）。
4. **回答「車已經過了」怎麼算（我的決定）：** 問題時間都在實際到點之前，所以回 `passed` 一定是錯的。這種答案**不算進 MAE**，另外算「誤判已過」的比例。MAE、RMSE 同時列「各方法自己答得出來的」和「三種都答得出來的共同部分」，避免某個方法靠跳過難題看起來比較準。
5. 指標：MAE、RMSE（分鐘）、實際時間落在 `eta_low`～`eta_high` 的比例、誤判已過比例、每種 `status` 的筆數。
6. 報告要寫：測試段用了哪幾天、每天幾筆、**答案本身是我們偵測出來的，不是人工記錄的真實到達**。

**門檻怎麼調（我的決定）：** 沒有人工記錄的真實到達，所以不能拿 MAE 調門檻（會自己證明自己）。做法：門檻固定 100 m，在開發段列出 50／100／150 m 各抓到多少到點（覆蓋率），放進報告當敏感度分析。表定偏差 P10／P90 用 100 m 偵測出的開發段到點算。

## 5. 程式放哪

| 位置 | 內容 |
|---|---|
| `backend/app/modules/eta/arrivals.py` | 到點判斷＋回補指令 |
| `backend/app/modules/eta/service.py` | `estimate_many(session, stop_ids, at, history_before=None, use_history=True, use_live=True)` 與單點的 `estimate`，對外只開這兩個 |
| `backend/app/modules/eta/evaluate.py` | 評分指令 |
| `backend/app/db/migrations/versions/0002_*.py` | `evidence_at` 欄位 |
| `backend/app/core/config.py` | 門檻 100 m、時段前後 60／90 分、GPS 間隔 15 分、即時 15 分、歷史最少 3 筆、最近 8 週、表定偏差 P10／P90 |
| `backend/app/api/stops.py` | `/stops/{id}/eta` 改呼叫 `eta.estimate` |

## 6. 實作者自己決定的事

- 4.1 用 SQL（PostGIS）還是 Python 算。171 萬筆 GPS，建議 SQL。
- 回補一次跑全部，還是分天跑。
- 測試資料怎麼造。

## 7. 要同步改的文件

- `backend-architecture.md` §4：`passed` 規則、`distance_speed` → `delay_shift`、`stop_arrivals` 欄位。
- `api-reference.md` §2.4、§3.2：真資料規則、`method` 值。
- `DESIGN.md` §6（ETA 方法）、§8（評估表的 Distance-Speed 改成今天遲到修正）、§13 ETA Engine 狀態、Change Log。
- 工作表 D1～D4。
