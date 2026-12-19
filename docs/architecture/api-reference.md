# API 說明（v0）

> **建立日期：** 2026-11-24
> **讀者：** 前端（接 API）、後端（把假資料換成真的）
> **依據：** `backend/app/api/schemas.py`（欄位以這個檔為準）。範例是 2026-11-24 實際呼叫得到的回應。
> **相關：** 分工與設計理由看 `docs/architecture/backend-architecture.md` §4、§6。App 怎麼接（網址、畫面流程、錯誤處理）看 `docs/architecture/app-integration.md`。

## 一分鐘看懂

| API | 做什麼 | 現在回什麼 | 負責人 | 預計換成真的 |
|---|---|---|---|---|
| `GET /health` | 檢查後端、資料庫、最新 GPS 時間 | ✅ **真的** | 待定 | 已完成 |
| `GET /stops/nearby` | 找我附近的收運點 | ✅ **真的** | 待定 | 已完成（2026-12-07） |
| `GET /stops/{id}` | 一個收運點的一週時段 | ✅ **真的** | 待定 | 已完成（2026-12-07） |
| `GET /stops/{id}/eta` | 垃圾車大概幾點到這個點 | ✅ **真的** | 待定 | 已完成（2026-12-07） |
| `POST /recommendations` | 推薦我去哪個點倒垃圾（含備案） | ✅ **真的** | 待定 | 已完成（2026-12-08） |
| `GET /routes/walk` | 走過去的路線（畫在地圖上） | ✅ **真的** | 待定 | 已完成（2026-12-07） |
| `POST /chat` | 用打字問 AI 助理 | ✅ **真的**（Claude；只有 Mock 測試，還沒用真的 Key 打過） | 待定 | 已完成（2026-12-08） |

接上面全部 API 的 App 負責人：待定。

**全部 API 都已換成真的，沒有假資料了。**

**自動產生的規格頁：** 後端跑起來後，打開 `http://<後端網址>/docs`，可以直接在網頁上試打每支 API。

## 1. 共通規則

### 1.1 時間

| 規則 | 說明 |
|---|---|
| 輸出 | 一律臺北時間，結尾是 `+08:00`，例如 `2026-11-24T19:03:00+08:00` |
| 輸入 `at` | 可選。ISO 8601 格式；**沒寫時區就當臺北時間**。沒給就用現在 |
| `at` 有什麼用 | 假裝現在是某個時間。晚上、週日沒車時，也能用歷史資料 Demo |
| 只有時刻的欄位 | `start`、`end` 是 `"19:00:00"`，沒有日期 |

接受 `at` 的 API：`/stops/nearby`、`/stops/{id}/eta`、`/recommendations`、`/chat`。

### 1.2 位置

| 規則 | 說明 |
|---|---|
| `lat` | 緯度，−90～90 |
| `lon` | 經度，−180～180 |
| 路線座標 | `[lon, lat]`，**經度在前**（GeoJSON 的順序） |
| 隱私 | 後端 log 只記方法、路徑、狀態碼，**不記使用者位置** |

### 1.3 錯誤

所有錯誤都是同一個格式：

```json
{"error": {"code": "validation_error", "message": "lat: Input should be less than or equal to 90"}}
```

| HTTP 狀態碼 | `code` | 什麼時候 |
|---|---|---|
| 422 | `validation_error` | 參數格式錯，或超出範圍（例如 `lat=999`） |
| 404 | `stop_not_found` | 收運點 id 不存在 |
| 404 | `not_found` | 網址打錯 |
| 429 | `rate_limited` | `/chat` 全站每分鐘超過 10 次 |
| 503 | `chat_unavailable` | `/chat` 暫時用不了（Claude 連不上或沒設 Key） |

錯誤訊息**不會**重複你傳的值（避免把位置印出來）。

## 2. 各支 API

### 2.1 `GET /health` — 後端還活著嗎

**用途：** App 啟動時檢查連不連得上；每天看 GPS 收集有沒有停（負責人：待定）。

**參數：** 無

**回應：**

| 欄位 | 意思 |
|---|---|
| `status` | 永遠是 `ok`（回得出來就代表後端活著） |
| `db` | `ok` 或 `error`（資料庫連不上） |
| `latest_gps_at` | 資料庫裡最新一筆 GPS 的時間；沒資料是 `null` |

```json
{"status": "ok", "db": "ok", "latest_gps_at": "2026-11-19T06:49:59+08:00"}
```

⚠️ `latest_gps_at` 太舊（例如超過 30 分鐘）＝ GPS 收集停了，不是後端壞了。

### 2.2 `GET /stops/nearby` — 我附近有哪些收運點

**用途：** 地圖標點、附近點列表。

**參數：**

| 參數 | 必填 | 意思 |
|---|---|---|
| `lat`、`lon` | ✅ | 使用者位置 |
| `radius` | | 搜尋半徑（公尺），100～2000，預設 500 |
| `at` | | 見 §1.1 |

**回應：** 收運點陣列，每個點：

| 欄位 | 意思 |
|---|---|
| `id` | 收運點 id，給 `/stops/{id}` 用 |
| `area`、`village`、`address` | 行政區、里、地址 |
| `lat`、`lon` | 收運點座標 |
| `geocode_level` | 座標多準，見 §3.1 |
| `today_slots` | 今天的收運時段：`kind`（`general` 一般垃圾／`recycle` 回收）、`start`、`end` |
| `distance_m` | 直線距離（公尺）。**只是參考**，推薦看的是步行時間 |

**規則（2026-12-07 起是真資料）：**

| 規則 | 說明 |
|---|---|
| 排序 | 由近到遠 |
| 最多幾個 | **50 個**（最近的 50 個）。市區半徑 2000 公尺會找到快 2,000 個點，手機標不完 |
| 不回傳的點 | 沒有座標的點、座標可疑（`suspect`）的點 |
| TGOS 補的座標 | `geocode_level` 回 `approx_nearby_number`（標「位置是大概的」） |
| 國定假日 | 點照樣回傳，但 `today_slots` 是空陣列 |
| 沒有點 | 回空陣列 `[]`，不是錯誤 |
| `start` 等於 `end` | 很常見，84004 原始資料就只給一個時刻 |

```json
[{"id": 1001, "area": "西區", "village": "示範里", "address": "臺中市西區示範路1號",
  "lat": 24.1481, "lon": 120.6742, "geocode_level": "exact",
  "today_slots": [{"kind": "general", "start": "19:00:00", "end": "19:10:00"},
                  {"kind": "recycle", "start": "19:00:00", "end": "19:10:00"}],
  "distance_m": 75}]
```

### 2.3 `GET /stops/{id}` — 這個點一週哪幾天收

**用途：** 收運點詳細頁。

**參數：** 網址裡的 `id`。不存在 → 404 `stop_not_found`。**沒有座標、座標可疑（`suspect`）的點也回 404**（`/stops/nearby` 本來就不會給出這些 id）。

**回應：** 和 §2.2 一樣的基本欄位（沒有 `today_slots`、`distance_m`），再加：

| 欄位 | 意思 |
|---|---|
| `car_licence` | 負責的垃圾車車牌。**84004 沒給車牌的點（6 個）是空字串 `""`**，App 顯示「未提供」 |
| `weekly` | 一週的時段：`weekday`（1＝星期一 … 7＝星期日）、`kind`、`start`、`end`。照星期、時間排序 |

`geocode_level` 規則同 §2.2（TGOS 座標回 `approx_nearby_number`）。

```json
{"id": 1001, "area": "西區", "village": "示範里", "address": "臺中市西區示範路1號",
 "lat": 24.1481, "lon": 120.6742, "geocode_level": "exact", "car_licence": "TEST-0001",
 "weekly": [{"weekday": 1, "kind": "general", "start": "19:00:00", "end": "19:10:00"}]}
```

### 2.4 `GET /stops/{id}/eta` — 垃圾車大概幾點到

**用途：** 收運點詳細頁顯示預計到達時間。也可以用它單獨測 ETA。

**參數：** 網址裡的 `id`，可選 `at`。不存在、沒有座標、座標可疑（`suspect`）→ 404 `stop_not_found`（同 §2.3）。

**回應（ETA 結果，最重要的格式）：**

| 欄位 | 意思 |
|---|---|
| `status` | 這個估計靠什麼算的，見 §3.2 |
| `eta` | 預計到達時間 |
| `eta_low`、`eta_high` | 最早、最晚可能幾點到（不確定的範圍） |
| `seen_at` | 只有 `maybe_passed` 且是「看到車提早經過」才有：今天看到車經過這個點的時間；其他情況是 `null` |
| `data_time` | 用到的 GPS 是幾點的資料；沒用 GPS 是 `null` |
| `scheduled_start`、`scheduled_end` | 表定時段。⚠️ **表定不等於實際到達** |
| `method` | 用哪個方法算：`schedule`（照表定）、`historical_avg`（歷史平均）、`delay_shift`（平常時間＋這台車今天遲到多少） |

**真資料的規則（2026-12-07，設計見 `docs/specs/2026-12-07-eta-design.md`）：**

| 規則 | 說明 |
|---|---|
| 判斷順序 | 今天不收／國定假日 → `no_data`。今天已偵測到車經過（只算表定開始 −30 分～結束 +45 分內的經過）→ 如果這個點是「常繞回來的點」、經過時間比表定開始早超過 10 分、而且現在 ≤ 表定結束 +45 分 → `maybe_passed`（有 `seen_at`），否則 `passed`。今天還沒看到經過 → 算基準（歷史或表定、即時遲到修正）：現在超過 `eta_high` 時，≤ 表定結束 +45 分 → `maybe_passed`（沒有 `seen_at`），超過才 `passed`；沒超過 → `live`／`stale`／`historical`／`schedule_only`。完整規則見 `docs/specs/2026-12-08-eta-maybe-passed-design.md` §5.2 |
| 表定（`method = schedule`） | `eta` = 時段中間。範圍**比表定寬**：開始 −9 分 ～ 結束 +9 分（開發段實測：比表定開始早的 P10、比表定結束晚的 P90，放設定檔，見 `docs/research/eta-arrivals.md`；2026-12-08 到點規則改後重算，原本 −16／+23）。因為有些時段開始＝結束（例如 19:00～19:00，約 5%），車又常晚到 |
| 歷史（`historical_avg`） | 這個點**同一個星期幾**、最近 8 週的到點時間平均，至少 3 筆。範圍＝最早～最晚 |
| 即時（`delay_shift`） | 車 15 分鐘內有 GPS，且今天已經過別的點：看最近 3 筆（60 分鐘內）比平常晚多少，取中位數，把這個點的平常時間整段往後推。今天還沒經過任何點 → 退回歷史或表定 |
| `data_time` | `live`：用到的最新 GPS 時間；`stale`：最後一筆 GPS 時間（讓使用者看到 GPS 停在幾點）；其他 `null` |
| `passed`、`no_data` | `eta`、`eta_low`、`eta_high`、`method` 都是 `null`；`passed` 照填表定時段，`no_data` 不填 |
| `maybe_passed`（2026-12-10） | 車可能已經過了，系統沒把握。有 `seen_at`（看到車提早經過）而且現在 ≤ 基準的 `eta_high` 時，照常給 `eta`、`eta_low`、`eta_high`、`method`、`data_time`（車可能回來的時間）；否則都是 `null`。沒看到車、只是超過 `eta_high` 時也都是 `null`。表定時段照填 |
| 只算一般垃圾 | 資源回收不估 |

即時（`live`）：

```json
{"status": "live", "eta": "2026-11-24T19:10:00+08:00",
 "eta_low": "2026-11-24T18:54:00+08:00", "eta_high": "2026-11-24T19:33:00+08:00",
 "data_time": "2026-11-24T18:55:00+08:00",
 "scheduled_start": "2026-11-24T19:00:00+08:00", "scheduled_end": "2026-11-24T19:00:00+08:00",
 "method": "delay_shift"}
```

只有表定時間（`schedule_only`）：

```json
{"status": "schedule_only", "eta": "2026-11-24T19:00:00+08:00",
 "eta_low": "2026-11-24T18:44:00+08:00", "eta_high": "2026-11-24T19:23:00+08:00",
 "data_time": null,
 "scheduled_start": "2026-11-24T19:00:00+08:00", "scheduled_end": "2026-11-24T19:00:00+08:00",
 "method": "schedule"}
```

可能已過（`maybe_passed`，車 18:41 提早經過，這個點常有這種情況；`eta` 是車可能回來的時間）：

```json
{"status": "maybe_passed", "eta": "2026-11-24T19:04:00+08:00",
 "eta_low": "2026-11-24T18:52:00+08:00", "eta_high": "2026-11-24T19:18:00+08:00",
 "data_time": null, "seen_at": "2026-11-24T18:41:00+08:00",
 "scheduled_start": "2026-11-24T19:00:00+08:00", "scheduled_end": "2026-11-24T19:00:00+08:00",
 "method": "historical_avg"}
```

### 2.5 `POST /recommendations` — 我該去哪個點

**用途：** App 主畫面，告訴使用者去哪裡、為什麼、有什麼風險。

**Body（JSON）：**

| 欄位 | 必填 | 意思 |
|---|---|---|
| `lat`、`lon` | ✅ | 使用者位置 |
| `at` | | 見 §1.1 |
| `deadline` | | 最晚幾點要倒完 |
| `radius_m` | | 搜尋半徑，100～2000，預設 500 |

```json
{"lat": 24.148, "lon": 120.674, "at": "2026-11-24T18:50:00"}
```

**回應：**

| 欄位 | 意思 |
|---|---|
| `at` | 用哪個時間算的 |
| `primary` | 主推薦；全部趕不上時是 `null` |
| `alternatives` | 備案，最多 2 個 |
| `message` | 特殊狀況的說明；平常是 `null`。三種文字見下表 |

| 情況 | `message` |
|---|---|
| 國定假日 | `今天是國定假日，停止沿街收運，請查環保局國定假日定點班表` |
| 附近沒有今天收一般垃圾的點 | `附近 {radius_m} 公尺內今天沒有收一般垃圾的點。` |
| 有點但都來不及 | `附近 {radius_m} 公尺內目前沒有確定趕得上的收運點。` |
| 有點但都來不及（只在 `/chat` 的 `recommend_stops` 帶比現在晚的 `depart` 時） | `{HH:MM} 出發，附近 {radius_m} 公尺內沒有確定趕得上的收運點。` |
| 同上，但現在到 `depart` 之間出發還趕得上某點（取最晚的出發時間，捨去到分鐘） | `{HH:MM} 出發，附近 {radius_m} 公尺內沒有確定趕得上的收運點。最晚 {HH:MM} 出發，可以趕上{address}（車預計 {HH:MM} 到）。` |

**怎麼算（2026-12-08 起是真資料，`docs/specs/2026-12-08-recommendation-design.md`）：** 直線最近、還沒過、今天有收的 10 個點，用 Valhalla 一次算步行。`slack_s = eta_low − (at + 步行) − 180 秒`；`slack_s ≥ 0` 且（有給 `deadline` 時）`eta ≤ deadline` 才算來得及。只回來得及的點：先比步行短，再比資料新（`live` > `stale` > `historical` > `schedule_only`）。

`primary` 和每個備案的內容：

| 欄位 | 意思 |
|---|---|
| `stop` | 收運點（同 §2.2 的一個點） |
| `walk` | 走過去要多久：`duration_s`（秒）、`distance_m`、`method`（`valhalla` 真實路線／`fallback` 直線粗估） |
| `eta` | 垃圾車幾點到（同 §2.4） |
| `slack_s` | 到了之後還能等幾秒。正的＝來得及。算不出來是 `null` |
| `feasible` | 來不來得及 |
| `risks` | 風險標籤，見 §3.3。空陣列＝沒有已知風險 |
| `reason` | 給使用者看的一句話理由（固定句型，備案前面加「備案：」） |

```json
{"at": "2026-11-24T18:00:00+08:00",
 "primary": {"stop": {"id": 1001, "...": "..."},
             "walk": {"duration_s": 120, "distance_m": 100, "method": "valhalla"},
             "eta": {"status": "schedule_only", "eta": "2026-11-24T19:00:00+08:00", "...": "..."},
             "slack_s": 2340, "feasible": true, "risks": ["schedule_only"],
             "reason": "走路 2 分鐘，車子預計 19:00 到（只有表定時間），到了大約等 58 分鐘。"},
 "alternatives": [{"stop": {"id": 1003, "...": "..."}, "reason": "備案：走路 3 分鐘，……", "...": "..."}],
 "message": null}
```

### 2.6 `GET /routes/walk` — 走過去的路線

**用途：** 在地圖上畫步行路線。

**參數（全部必填）：** `from_lat`、`from_lon`（起點）、`to_lat`、`to_lon`（終點）

**回應：** `duration_s`、`distance_m`、`method`（同 §2.5 的 `walk`），再加：

| 欄位 | 意思 |
|---|---|
| `coordinates` | 路線上的點，`[lon, lat]` 陣列，照順序連起來就是路線 |

```json
{"duration_s": 300, "distance_m": 350, "method": "fallback",
 "coordinates": [[120.674, 24.148], [120.6741, 24.14805], [120.6742, 24.1481]]}
```

**規則（2026-12-07 起是真資料）：**

| 情況 | 回什麼 |
|---|---|
| 正常 | 問 Valhalla（FOSSGIS 公開伺服器）的步行路線，`method = valhalla`。約 1 秒 |
| Valhalla 錯誤、找不到路、超過 5 秒 | 直線粗估：距離 = 直線 × 1.3，時間 = 距離 ÷ 每秒 1.2 公尺，`method = fallback`。`coordinates` 只有起點和終點 2 個點（畫成一條直線），App 要標「粗估」 |

⚠️ 路線資料來自 OpenStreetMap，App 畫路線時要標出處「© OpenStreetMap contributors」。

### 2.7 `POST /chat` — 問 AI 助理

**用途：** 對話畫面。AI 會用後端的真實資料回答，**不自己編時間或地點**。

**Body（JSON）：**

| 欄位 | 必填 | 意思 |
|---|---|---|
| `message` | ✅ | 使用者的問題，1～500 字 |
| `lat`、`lon` | ✅ | 使用者位置 |
| `at` | | 見 §1.1 |
| `history` | | 這段對話前幾輪的問答，舊到新，最多 5 輪：`[{"question": "1～500 字", "reply": "1～4000 字"}]`。不送就是一問一答。後端不存對話，要接著問就由 App 每次帶上（2026-12-18 加，見 `docs/specs/2026-12-18-chat-history-design.md`） |

**回應：**

| 欄位 | 意思 |
|---|---|
| `reply` | AI 的回答（繁體中文） |
| `tool_results` | AI 回答時查了哪些資料（給 App 顯示依據用），照查詢順序排；沒查就是空陣列 |
| `at` | 用哪個時間 |

**`tool_results` 每一筆：**

| 欄位 | 意思 |
|---|---|
| `tool` | `recommend_stops`（推薦，同 §2.5）、`nearby_stops`（附近最近 10 個點，每個附 ETA）或 `day_schedule`（附近最近 10 個點在某一天幾點到，`docs/specs/2026-12-17-chat-day-schedule-design.md`） |
| `input` | AI 給工具的參數，例如 `{"deadline": "19:00"}`、`{"depart": "19:00"}`（今天幾點才出發，從那時開始算來不來得及，`docs/specs/2026-12-18-chat-depart-time-design.md`）、`{"date": "2026-12-08"}`；位置和時間是後端自動帶的，不在這裡。使用者只說一個時間、沒說是出發還是倒完時，AI 不呼叫工具，`reply` 會反問並給兩句可以照著回的話 |
| `result` | 完整結果（含座標）。`recommend_stops` 的格式同 §2.5 的回應；`nearby_stops` 是 `{"stops": [{"stop": §2.2 的一筆, "eta": §2.4 的格式或 null}]}`；`day_schedule` 是 `{"date", "weekday", "relation", "message", "latest_gps_at", "gps_stale", "stops": [{"stop": §2.2 的一筆（`today_slots` 是那一天的時段）, "arrival": {"source": "actual" \| "estimated" \| "seen" \| "none", ...}}]}`，欄位見該 spec §4.3 |
| `error` | 只有工具出錯時才有（例如 AI 給的時間格式錯），這時沒有 `result` |

範例（回答文字是**示意**，不是真的 Claude 輸出）：

```json
{
  "reply": "（示意）建議走到測試路1號，步行約 2 分鐘，垃圾車預計 19:00 左右到。這是照表定時間估的，可能不準。",
  "tool_results": [
    {"tool": "recommend_stops", "input": {}, "result": {"at": "2026-12-07T18:00:00+08:00", "primary": {"...": "同 §2.5"}, "alternatives": [], "message": null}}
  ],
  "at": "2026-12-07T18:00:00+08:00"
}
```

**錯誤和特殊情況：**

| 情況 | 回什麼 |
|---|---|
| 全站每分鐘超過 10 次 | 429，`code` = `rate_limited`（格式錯的請求 422 不算次數） |
| Claude 連不上、回空白、回答被截斷 | 503，`code` = `chat_unavailable`；`/recommendations` 不受影響，App 可以改用按鈕 |
| 沒設 Key（也沒有 `ant auth login`） | 503，`code` = `chat_unavailable`（2026-12-11 修正：之前會回 500 純文字） |
| Claude 拒絕回答 | 200，`reply` 固定是「這個問題我沒辦法回答。」 |

**隱私：** 交給 Claude 的工具結果會先拿掉所有 `lat`、`lon`（收運點座標離使用者很近，等於透露位置）。App 拿到的 `tool_results` 保留座標。後端 log 只記呼叫次數、工具名稱、token 數和 request id，不記問題內容和位置。

設計細節：`docs/specs/2026-12-08-chat-design.md`。

## 3. 代碼對照

### 3.1 `geocode_level`：座標多準

| 值 | 意思 | App 建議 |
|---|---|---|
| `exact` | 地址完全對到門牌 | 正常顯示 |
| `approx_suffix` | 去掉「號前」「號旁」才對到 | 正常顯示 |
| `approx_base_number` | `263之1號` 對不到，用 `263號` | 正常顯示 |
| `approx_nearby_number` | 用同一條路最近的門牌（差 10 號以內） | 標「位置是大概的」 |

### 3.2 ETA `status`

| 值 | 意思 | 推薦怎麼處理 |
|---|---|---|
| `live` | 車 15 分鐘內有 GPS，且今天已經過別的點，用「今天遲到多少」修正 | 正常 |
| `historical` | 沒有可用 GPS，用這個點**過去同一個星期幾**的到達時間估計 | 可推薦，標風險 |
| `schedule_only` | 沒有可用 GPS，也沒有足夠的歷史，只能照表定時間 | 可推薦，標風險 |
| `stale` | 有 GPS，但超過 15 分鐘沒更新。改用歷史或表定時間估計，看 `method` 就知道是哪個 | 可推薦，標「GPS 過期」 |
| `passed` | 車已經過了：今天已偵測到車經過這個點（不是「常繞回來的點」，或不是提早經過），或現在已超過表定結束 +45 分仍沒看到車 | 不推薦 |
| `maybe_passed` | 車可能已經過了，不確定：常繞回來的點車提早經過一次（有 `seen_at`），或沒看到車但已超過 `eta_high`（到表定結束 +45 分前）。**舊版 App 不認得這個值時，先當成「已過」處理** | 不推薦 |
| `no_data` | 今天不收一般垃圾，或今天是國定假日 | 不推薦 |

**估計的優先順序：** 即時 GPS → 歷史到達時間 → 表定時間。前面的沒有，才用後面的。

### 3.3 推薦的 `risks`

| 值 | 意思 |
|---|---|
| `gps_stale` | 車子的 GPS 太舊 |
| `historical_only` | 沒有即時 GPS，只能用過去的到達時間估計 |
| `schedule_only` | 只有表定時間，沒有即時 GPS，也沒有歷史 |
| `approx_location` | 收運點座標是大概的 |
| `walk_fallback` | 步行時間是直線粗估，不是真實路線 |

## 4. 換成真資料前要先決定的事

下面這些地方，`schemas.py` 的規格和資料庫裡的真資料對不上。換成真資料時會出錯，**要架構師和做 App 的人一起決定**才能改（規格改了，App 也要跟著改）。

| # | 問題 | 會怎樣 | 影響的 API |
|---|---|---|---|
| 1 | ✅ **已決定（2026-12-07）：不回傳。** 資料庫有 81 個點的 `geocode_level` 是 `suspect`（座標可疑），但 §3.1 沒有這個值 | `/stops/nearby` 已過濾掉；`/stops/{id}`、`/recommendations` 換真資料時照同規則處理 | `/stops/*`、`/recommendations` |
| 2 | ✅ **已決定（2026-12-07）：當成 `approx_nearby_number`。** TGOS 補的 263 個點，資料庫存 `tgos`；人工補的還沒有 | 規格不用改，App 標「位置是大概的」 | 同上 |
| 3 | ✅ **已決定（2026-12-07）：回 404。** `lat`、`lon` 規定一定要有值，但 611 個點沒有座標 | `/stops/{id}` 查這些點回 404 `stop_not_found`，規格不用改 | `/stops/{id}` |
| 4 | ✅ **已決定（2026-12-07）：回空字串 `""`。** `car_licence` 規定一定要有值，但資料庫裡有 6 個點是空的（`NULL`） | 規格不用改，App 看到 `""` 顯示「未提供」 | `/stops/{id}` |

## 5. 改規格的規則

- 欄位名稱就是前後端的約定。**要改任何欄位，先告訴架構師和做 App 的人。**
- 改了 `schemas.py`，同步更新這份文件和相關測試。
