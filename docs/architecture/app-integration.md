# App 接後端指南

> **建立日期：** 2026-12-11
> **讀者：** 做 Android App、要把畫面接上後端的人
> **這份講「怎麼接」。** 每個欄位的意思看 `docs/architecture/api-reference.md`（欄位以 `backend/app/api/schemas.py` 為準）。
> **依據：** 2026-12-11 在本機實際呼叫（`main` 754ba03，`api`、`db`、`worker` 三個容器都在跑）。

## 一分鐘看懂

**可以接了。** 7 支 API 都回真資料，GPS 每 5 分鐘自動更新。

但有 4 件事要先知道：

| # | 要注意 | 一句話 |
|---|---|---|
| 1 | **手機要連得到後端** | 後端只開在主機的 `127.0.0.1`。手機要用模擬器、USB 或公開網址，見 §1 |
| 2 | **ETA 多了 `maybe_passed`** | App 不認得的 `status` 一律當「已過」，不然會閃退，見 §4 |
| 3 | **`/chat` 還沒用真的 Claude 試過** | 現在沒設 Key，會回 503 `chat_unavailable`（見 §6）。App 要能退回用按鈕推薦 |
| 4 | **公開網址每次重開都會換** | 不要寫死在 App 裡，做成可以改的設定，見 §1.2 |

## 1. 後端網址

### 1.1 用哪個網址

| 你在用 | 後端網址 | 備註 |
|---|---|---|
| Android 模擬器 | `http://10.0.2.2:8000` | `10.0.2.2` = 模擬器看到的主機 |
| 實機，接 USB | 先跑 `adb reverse tcp:8000 tcp:8000`，再用 `http://127.0.0.1:8000` | 拔掉 USB 就斷 |
| 實機，不接線（Demo） | `https://xxxx.trycloudflare.com`（§1.2） | 行動網路也能連 |
| ❌ 同一個 Wi-Fi 用主機的區網 IP | **連不到** | `docker-compose.yml` 只開在 `127.0.0.1:8000`，這是故意的（不讓同網路的人亂連） |

⚠️ 本機網址是 `http`，App 的 **debug 版要允許 cleartext（明文 `http`）**。公開網址是 `https`，不用。

### 1.2 開公開網址（顧主機的人做）

```powershell
docker compose --profile tunnel up -d
docker compose logs tunnel | Select-String "https://.*trycloudflare.com"
```

用**最後一行**的網址，等 30 秒再測。

| ⚠️ | 說明 |
|---|---|
| 網址會換 | 重開機、重開 Docker、`tunnel` 容器重啟，網址就換。**App 要有地方可以改網址**（例如設定頁或 debug 選單），不要寫死 |
| 網址是公開的 | 拿到的人都能打。只貼在組內群組 |
| 不保證不斷線 | 只適合測試和 Demo |
| 學校網路可能擋 | 連不上就改用手機熱點 |

詳細：`docs/docker-guide.md` §5～§6、`docs/architecture/deploy-host.md`。

### 1.3 確認連得上

在手機瀏覽器開 `<網址>/health`，看到這樣就對了：

```json
{"status":"ok","db":"ok","latest_gps_at":"2026-12-11T14:45:02+08:00"}
```

在電腦瀏覽器開 `<網址>/docs`，可以直接試打每支 API（Swagger 頁面）。

## 2. 啟動後端（顧主機的人做）

| 步驟 | 指令 | 成功的樣子 |
|---|---|---|
| 1. 開 Docker Desktop | 它**不會自己開**，要手動開 | `docker info` 有回應 |
| 2. 開後端 | `docker compose up -d` | `docker compose ps`：`api`、`db`、`worker` 都是 `Up` |
| 3. 要給手機連 | §1.2 的兩行指令 | 拿到 `https://...trycloudflare.com` |
| 4. 檢查 | 開 `<網址>/health` | `"db":"ok"` |

**電腦要一直開著。** 關機、睡眠、Docker 關掉時，API 連不到，GPS 也不會收集（那段時間的 GPS 補不回來）。

## 3. 每個畫面打哪支 API

| 畫面 | 打哪支 | 什麼時候打 |
|---|---|---|
| 開 App | `GET /health` | 一次。連不到 → 顯示「連不到伺服器」 |
| 頁首：「📍 西區」 | `GET /stops/nearby` | 出發位置改變時（見 §3.2） |
| 主畫面：「我該去哪倒」 | `POST /recommendations` | 使用者按按鈕時 |
| 主畫面：畫路線 | `GET /routes/walk` | 使用者點了某個推薦點 |
| 地圖：附近的點 | `GET /stops/nearby` | 打開地圖、或使用者移動地圖後 |
| 收運點詳細頁 | `GET /stops/{id}` ＋ `GET /stops/{id}/eta` | 點進某個點時，兩支可以一起打 |
| 對話 | `POST /chat` | 使用者送出訊息時 |

建議的主流程：

```
開 App → /health
   ↓
按「我該去哪倒」→ /recommendations
   ↓ primary 不是 null
顯示 primary（＋ alternatives 當備案）→ 使用者點一個 → /routes/walk 畫路線
   ↓ primary 是 null
顯示 message（例如「今天是國定假日…」）
```

**推薦畫面不用再另外打 `/stops/{id}/eta`。** `/recommendations` 回的每一個點已經帶 `eta`。

### 3.1 Demo 小技巧：`at`

晚上或週日沒車時，可以帶 `at` 假裝是別的時間（例如 `"at": "2026-12-11T18:30:00"`，沒寫時區就當臺北時間）。

- 支援的 API：`/stops/nearby`、`/stops/{id}/eta`、`/recommendations`、`/chat`。
- **正式版不要帶 `at`**，讓後端用現在時間。可以做成 debug 選項。

### 3.2 頁首顯示目前在哪區

右上角的「📍 西區」**只是顯示**，不能拿來查詢。推薦一定要有經緯度，才算得出走路要多久。

| 步驟 | 做什麼 |
|---|---|
| 1 | 使用者按「使用目前位置」或「在地圖上選位置」→ 拿到 `lat`、`lon` |
| 2 | 打 `GET /stops/nearby?lat=24.14&lon=120.67&radius=2000`（參數是 `radius`，不是 `radius_m`） |
| 3 | 取清單**第一筆**（最近的站）的 `area`，顯示成「📍 西區」 |
| 4 | 同一組 `lat`、`lon` 拿去打 `POST /recommendations` |

- 第 2、4 步可以一起打，不用等。
- 清單已經按距離排好，第一筆就是最近的（`backend/app/modules/gis/service.py` 的 `NEARBY_SQL`）。
- `area` 只有區名（例如 `西區`）。要顯示「臺中市」請 App 自己加。

| ⚠️ 情況 | 會怎樣 | App 要做 |
|---|---|---|
| 位置在兩區交界附近 | 最近的站可能在隔壁區，標籤會不準 | 可以接受，這只是顯示用 |
| 2 公里內沒有站（例如點到臺中以外） | 回傳空清單 `[]` | 顯示「不在服務範圍」 |

這是用「最近的收運點在哪一區」來猜，**不是**查行政區界。後端沒有行政區界資料，也沒有用行政區查詢的參數（2026-12-15 決定：先不做）。

## 4. 解析回應（最容易閃退的地方）

### 4.1 寬鬆解析

| 規則 | 為什麼 |
|---|---|
| **忽略不認得的欄位** | 後端之後可能加欄位（例如 `seen_at` 就是後來加的） |
| **enum 要有「不認得」的值** | `status`、`geocode_level`、`risks` 之後都可能加新值 |
| **很多欄位會是 `null`** | 見下表 |

| 可能是 `null` 的欄位 | 什麼時候 |
|---|---|
| `eta`、`eta_low`、`eta_high`、`method` | `passed`、`no_data`，以及大部分的 `maybe_passed` |
| `seen_at` | 除了「看到車提早經過」的 `maybe_passed` 以外都是 |
| `data_time` | 沒用到 GPS 時（大多是 `live`、`stale` 以外的狀態） |
| `scheduled_start`、`scheduled_end` | `no_data` 時 |
| `primary` | 附近沒有來得及的點 |
| `slack_s` | 算不出來時 |
| `latest_gps_at` | 資料庫沒有 GPS 時 |

### 4.2 時間

- 全部是 ISO 8601，結尾 `+08:00`，例如 `2026-12-11T19:02:30+08:00`。用 `OffsetDateTime` 解析。
- `today_slots`、`weekly` 裡的 `start`、`end` 只有時刻（`"19:00:00"`），用 `LocalTime`。

### 4.3 座標

- 收運點的 `lat`、`lon` 是一般順序。
- **`/routes/walk` 的 `coordinates` 是 `[lon, lat]`，經度在前**。畫線前要對調，不然線會畫到海裡。

### 4.4 ETA 怎麼顯示

| `status` | 畫面上寫什麼（建議） | 能不能去 |
|---|---|---|
| `live` | 「預計 19:02 到（即時）」 | ✅ |
| `stale` | 「預計 19:02 到（GPS 停在 14:44）」，用 `data_time` | ✅ 標風險 |
| `historical` | 「預計 19:02 到（依過去紀錄）」 | ✅ 標風險 |
| `schedule_only` | 「預計 19:02 到（只有表定時間）」 | ✅ 標風險 |
| `maybe_passed` | 「車可能已經過了」。有 `seen_at`：「18:41 看到車經過，可能還會回來，約 19:04」 | ⚠️ 不建議 |
| `passed` | 「車已經過了」 | ❌ |
| `no_data` | 「今天沒有收一般垃圾」 | ❌ |
| **不認得的值** | **當成 `passed`** | ❌ |

- 顯示範圍時用 `eta_low`～`eta_high`，例如「18:52～19:13」。**不要只秀 `eta` 一個時間**，車常常不準時。
- `scheduled_start`、`scheduled_end` 是**表定時間，不是實際到達時間**，要分開寫。

### 4.5 其他要標示的東西

| 看到 | App 要做 |
|---|---|
| `geocode_level` = `approx_nearby_number` | 標「位置是大概的」 |
| `walk.method` = `fallback` | 標「步行時間是粗估」，路線只有 2 個點（一條直線） |
| `car_licence` = `""` | 顯示「未提供」 |
| `risks` 不是空陣列 | 每個風險顯示一個小標籤（對照 `api-reference.md` §3.3） |
| 畫了步行路線 | 標出處「© OpenStreetMap contributors」 |
| `reason` | 直接顯示，後端已經寫好中文句子 |

## 5. 錯誤和逾時

### 5.1 錯誤格式

正常的錯誤是 JSON：

```json
{"error": {"code": "stop_not_found", "message": "Not Found"}}
```

| HTTP | `error.code` | App 要做 |
|---|---|---|
| 422 | `validation_error` | 參數錯了，是 App 的 bug。開發時印出 `message` |
| 404 | `stop_not_found` | 「找不到這個收運點」 |
| 404 | `not_found` | 網址打錯，是 App 的 bug |
| 429 | `rate_limited` | 只有 `/chat`。「太多人在問，請等一下再試」 |
| 503 | `chat_unavailable` | 只有 `/chat`。「AI 助理暫時不能用」＋給「用按鈕推薦」 |
| **500** | **可能不是 JSON** | 程式沒接到的錯，回的是純文字 `Internal Server Error`。**先看 HTTP 狀態碼，再試著解析 JSON**，解析失敗就顯示「伺服器出錯」 |

連不到（沒網路、網址換了、主機關了）→「連不到伺服器」，並提醒檢查網址。

### 5.2 逾時建議

| API | 平常多久 | 建議 timeout |
|---|---|---|
| `/health`、`/stops/*` | 很快 | 10 秒 |
| `/routes/walk` | 約 1 秒（後端問外部路線服務，最多等 5 秒，超過就改粗估） | 15 秒 |
| `/recommendations` | 1～幾秒（一樣會問外部路線服務） | 20 秒 |
| `/chat` | 還沒實測（§6）。每次問 Claude 最多 15 秒，可能問好幾次 | 60 秒，期間顯示「思考中…」 |

**不要自動重試 `/chat`**：會吃掉全站每分鐘 10 次的額度，也會多花錢。

## 6. `/chat` 現況

| 項目 | 現況 |
|---|---|
| 程式 | 已完成，只有 Mock 測試（假的 Claude） |
| 真的 Claude | **還沒試過**，要先申請 Key（會花錢） |
| 沒設 Key 時 | 回 503 `chat_unavailable`（2026-12-11 實測；這天之前的版本會回 500 純文字） |
| 次數限制 | 全站每分鐘 10 次，超過回 429 |
| 回什麼 | `reply`（中文回答）＋ `tool_results`（AI 查了哪些資料，含座標，可以拿來在地圖上標點） |
| 接著問 | 選填 `history`：App 每次帶最近 5 輪問答，AI 才看得懂「那 19:30 呢」。後端不存對話；不帶就是一問一答（網頁 2026-12-18 起有帶，Android 還沒有） |

**App 的做法：** `/chat` 只要不是 200，就顯示「AI 助理暫時不能用」，並給一個按鈕直接打 `/recommendations`。這樣不管 503 還是其他錯誤，App 都不會壞。

## 7. 隱私

| 規則 | 說明 |
|---|---|
| 只在需要時送位置 | 使用者按按鈕、開地圖時才送，**不要背景一直送** |
| 要先取得定位權限 | 沒給權限時，讓使用者在地圖上自己點一個位置 |
| App 不要把位置寫進 log | 後端也不記（`AGENTS.md` §9.4） |
| `tool_results` 有座標 | 只用來顯示，不要存起來 |

## 8. 接完的檢查清單

| ☐ | 檢查 | 怎麼測 |
|---|---|---|
| ☐ | 模擬器連得到 | 模擬器用 `http://10.0.2.2:8000`，開 App 不顯示「連不到」 |
| ☐ | 實機外網連得到 | 手機關 Wi-Fi，用 `https` 公開網址 |
| ☐ | 網址可以改 | 換一個網址，不用重新安裝 App |
| ☐ | 頁首區名對 | 在地圖上選西區的一個點，頁首顯示「西區」；選臺中以外的點，顯示「不在服務範圍」 |
| ☐ | 推薦有結果 | 帶 `at` 為某天 18:30，在臺中市區按推薦，有 `primary` |
| ☐ | 推薦沒結果 | 帶 `at` 為某天 23:30（當天的車都收完了），`primary` 是 `null`，顯示 `message`，不閃退 |
| ☐ | 7 種 ETA 都不閃退 | 特別是 `maybe_passed`、`passed`、`no_data`（欄位是 `null`） |
| ☐ | 路線畫對位置 | `[lon, lat]` 有對調，線在街上 |
| ☐ | `/chat` 壞掉不閃退 | 沒設 Key 時打就是 503，應顯示「暫時不能用」＋按鈕 |
| ☐ | 錯誤不閃退 | `/stops/999999999` 回 404，顯示「找不到」 |
| ☐ | 標示 | 「位置是大概的」「粗估」「© OpenStreetMap contributors」 |

## 9. 有問題找誰、改規格

- 欄位名稱是前後端的約定。**要改任何欄位，先告訴後端和做 App 的人**（`api-reference.md` §5）。
- 後端回的資料怪怪的：附上 API、參數（**位置可以模糊到小數點後 2 位**）、時間、HTTP 狀態碼。
