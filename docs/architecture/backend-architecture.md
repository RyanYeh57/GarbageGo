# 後端架構（v1 實作版）

> **狀態：** Approved（架構師 2026-11-22 確認；含 §9 新增套件）
> **建立日期：** 2026-11-22
> **對應：** `DESIGN.md` §3、§10；概念草稿見 `docs/architecture/modular-monolith.md`；選型見 `docs/architecture/p1-tech-selection.md`
> **用途：** 把概念架構落成「資料夾、模組介面、資料表、API」，讓 4 個人可以**同時開工、最後接得起來**。

## 一分鐘看懂

| 問題 | 答案 |
|---|---|
| 做什麼 | 使用者在 App 給位置，後端回「去哪個收運點來得及、為什麼、資料多新」 |
| 後端長怎樣 | 一份 Python 程式（FastAPI）+ 一個資料庫（PostgreSQL + PostGIS），用 Docker 包起來 |
| 放在哪 | 一位組員不關機的電腦；Cloudflare Tunnel 開一個 `https` 網址給 App 連 |
| 資料哪來 | 臺中市開放資料：收運點與時段（84004）、垃圾車 GPS（83558）；座標用門牌資料自己比對 |
| 怎麼判斷來得及 | 車最早可能幾點到 −（現在 + 走過去要多久）− 3 分鐘緩衝。大於等於 0 就來得及 |
| 最重要的規矩 | 時間、距離、座標都由程式算，LLM 不能自己編；GPS 太舊、只有表定時間，都要明講 |

**想知道誰做什麼** → `docs/plans/2026-11-22-backend-work-plan.md`。**第 1 週施工細節** → `docs/plans/2026-11-22-week1-backend-foundation.md`。

## 1. 目標與限制

**目標：** 約 4 週內做出可 Demo 的版本：使用者在 Android App 上給位置 → 後端回傳「附近哪個收運點趕得上、為什麼、資料多新」。

**限制：**

- 時間約 1 個月、4 人。
- 數字（座標、距離、步行時間、ETA）只能由程式算，LLM 不能自己編（`AGENTS.md` §9.2）。
- 不能把表定時間當成實際到達時間；過期 GPS 不能當即時位置。
- 不記錄使用者精確位置到 log（`AGENTS.md` §9.4）。

**不做（v1）：** 使用者帳號登入、推播通知、RAG、微服務拆分、多縣市。

**國定假日不支援（架構師決定 2026-11-22）：** 國定假日臺中市停止沿街收運，全部改成定時定點，班表另外公告，不在 84004 裡（`docs/proposal/02-introduction.md` [I4][I5]）。v1 不匯入假日班表。做法：

- 設定檔放一份國定假日日期清單。115 年（2026）依環保局公告：1/1、2/17、2/19、2/28、4/4、5/1、6/19、9/25、9/28、10/10、12/25（來源 [I5]，<https://cleaner.epb.taichung.gov.tw/schedule.aspx>）。
- WHEN `at` 的日期（臺北時間）在清單內 THEN `/recommendations` 回 `primary = null`、`alternatives = []`，`message` 寫「今天是國定假日，停止沿街收運，請查環保局國定假日定點班表」；`/stops/nearby` 照常回傳，但不標今天的時段。
- 2027 年以後的日期要等環保局公告再補。

**範圍（架構師決定）：** v1 只推薦**一般垃圾**。資源回收時段只顯示、不參與推薦（回收車與 84004 車牌的對應還沒驗證，見 `opendata-api-check.md` §9.4）。

## 2. 系統全貌

```mermaid
flowchart LR
    App[Android App<br/>Compose + MVVM] -- REST JSON --> API
    App -- 底圖圖磚 --> NLSC[國土測繪中心 WMTS]

    subgraph Backend[後端（Docker Compose，一台主機）]
        API[api<br/>FastAPI]
        Worker[worker<br/>每 5 分鐘抓 GPS]
        DB[(PostgreSQL + PostGIS)]
        API --> DB
        Worker --> DB
    end

    Worker -- 每 5 分鐘 --> TC[臺中市 83558<br/>垃圾車 GPS API]
    API -- 步行時間 --> VAL[Valhalla<br/>FOSSGIS 公開伺服器]
    API -- tool calling --> LLM[Claude API]
```

- **App 不直接呼叫** Valhalla、臺中市 API 或 Claude。API Key 全部留在後端 `.env`。
- **api** 和 **worker** 是同一份程式碼、兩個程序（process）。worker 只負責定時抓資料，掛掉不影響 api 查詢。

### 2.1 部署位置（架構師決定：組員一台不關機的電腦 + Cloudflare Tunnel）

| 項目 | 做法 |
|---|---|
| 主機 | 一位組員的電腦，長時間開機，跑 Docker Compose（`db`、`api`、`worker`） |
| 對外網址 | Cloudflare Tunnel 把本機 `api` 開成 `https` 網址，不用開防火牆或固定 IP。`db`、`api` 的 port 只開給本機（`127.0.0.1`），外面只能走 Tunnel |
| 網址會變嗎 | 免帳號的 Quick Tunnel 每次重啟網址都會變；要固定網址需 Cloudflare 帳號＋自己的網域（開工時確認） |
| App 怎麼連 | App 設定頁可以改「後端網址」，網址變了不用重新打包 App（負責人：待定） |
| 開機自動啟動 | Docker Desktop 開機自動啟動；Compose 服務設 `restart: unless-stopped`；電源設定關閉睡眠 |
| 斷線要知道 | `/health` 回最新 GPS 時間；每天看一次（負責人：待定），超過 30 分鐘沒新資料就處理 |
| 資料備份 | 每週把資料庫 dump 一份到別的地方（例如雲端硬碟），電腦壞掉才救得回來 |

**已知風險：** 這台電腦重開機、斷網或關機時，GPS 收集和 Demo 會一起停。對策是上面的自動啟動、每天檢查，以及第 4 週的 Demo 備援資料（用 `at` 參數＋歷史資料，不靠即時連線也能 Demo）。

### 2.2 本機開發（架構師決定 2026-11-22：每個人都能在自己電腦跑，包括資料庫）

| 項目 | 做法 |
|---|---|
| 程式 + 資料庫 | 每個人（含做 App 的人）在自己電腦跑 `docker compose up -d --build`，就有自己的 `db`、`api`、`worker`。`api` 啟動時自動建資料表（`alembic upgrade head`） |
| 資料怎麼來 | **架構師的資料庫匯出檔**（2026-12-11 起，取代資料包），放組內 Google Drive（連結問架構師，不寫進 repo）。還原：`scripts/db/restore-devdb.ps1`，步驟見 `docs/docker-guide.md` §4 |
| 匯出檔內容 | `collection_stops`（含 TGOS 補的座標）、`collection_schedules`、`stop_arrivals`（全部歷史到點）。**不含原始 GPS**（`vehicle_observations` 約 800 MB）；只有資料、不含資料表定義（資料表由各自的 `alembic` 建）。檔名帶日期和資料表版本，例如 `garbagego-devdb-2026-12-11-r0004.dump`，約 8 MB |
| 誰做 | 架構師在自己電腦跑 `scripts/db/export-devdb.ps1`，上傳 Google Drive，在群組通知（附 sha256） |
| 匯出檔更新 | 收運點、到點規則改了，或資料表改了（新的 migration）就重新匯出。組員重跑還原腳本即可（腳本會先清空那 3 張表），**不用** `down -v` |
| 即時 GPS | 每個人的 `worker` 自己收（每 5 分鐘抓一次政府 API）。只有電腦開著才收得到 |
| 不用匯出檔的事 | 跑測試（用 `tests/` 裡的小份假資料） |
| 只在架構師電腦做的事 | 全部歷史原始 GPS、`d1`～`d7` 驗證、ETA 評估（要原始 GPS） |
| 前端連本機後端 | 模擬器用 `http://10.0.2.2:8000`；實機先跑 `adb reverse tcp:8000 tcp:8000`，再連 `http://127.0.0.1:8000`。port 只開給本機也能用 |

**為什麼從資料包改成匯出檔（2026-12-11，架構師決定）：** 原本（2026-11-22）怕資料表常改，選了只放原始檔的資料包 `garbagego-devdata-v1`。但資料包只有 1 天 GPS、沒有 TGOS 座標，組員的 ETA 幾乎只能照表定。現在資料表已穩定，匯出檔只放資料、還原時由各自的 `alembic` 建表，資料表加了可以是空值（或有預設值）的欄位也還原得進去，其他改法還原會報錯，要重新匯出；組員拿到的收運點和到點紀錄跟架構師一樣，Demo 結果一致。舊資料包不再更新。

> ⚠️ `docker compose down -v` 會**刪掉整個資料庫**。只在自己電腦用，**部署主機不能用**。

## 3. 資料夾結構

```text
backend/
├── app/
│   ├── main.py                 # FastAPI 入口，掛載 routers
│   ├── core/                   # 設定（讀 .env）、時間工具（Asia/Taipei）、log
│   ├── db/                     # 連線、ORM models、migrations
│   ├── api/                    # HTTP 層：只做參數驗證與組裝回應
│   │   ├── schemas.py          # ★ API 規格（Pydantic），前後端共同依據
│   │   ├── stops.py
│   │   ├── recommendations.py
│   │   ├── routes.py
│   │   └── chat.py
│   └── modules/                # 領域模組：每個模組對外只開放 service.py
│       ├── ingestion/          # 84004 匯入、座標匯入、GPS 收集 worker
│       ├── gis/                # 附近收運點、步行時間（Valhalla + 降級）
│       ├── eta/                # 到點判斷、ETA Baseline、資料新鮮度
│       ├── recommendation/     # slack 計算、排序、備案、理由
│       └── agent/              # Claude tool calling、/chat 流程
├── tests/                      # 依模組分資料夾；外部 API 一律 mock
├── Dockerfile
docker-compose.yml               # db、api、worker
.env.example                     # 只放變數名稱，不放真 Key
scripts/geocode/                 # 既有的門牌比對腳本（輸出給 ingestion 匯入）
```

**依賴方向（只能往下呼叫）：**

```text
api  →  agent  →  recommendation  →  gis, eta  →  db
                                     ingestion →  db
```

- 模組之間**只呼叫對方的 `service.py`**，不直接查對方的資料表。
- `agent` 不做任何計算，只呼叫 `recommendation`、`gis`、`eta` 的 service。

## 4. 模組介面（各模組的「合約」）

先寫好這些函式的輸入輸出，各自實作時就不會互相卡住。第 1 週先用假資料版本頂著。

| 模組 | 函式 | 輸入 | 輸出 | 負責人 |
|---|---|---|---|---|
| gis | `find_nearby_stops` | 位置、半徑（公尺）、時間 | 候選收運點清單（id、地址、座標、座標品質、今天時段、直線距離） | 待定 |
| gis | `walk_times` | 起點、多個收運點 | 每點的步行秒數、距離、方法（`valhalla`／`fallback`） | 待定 |
| gis | `walk_route` | 起點、終點 | 路線座標陣列（WGS84） | 待定 |
| eta | `estimate` | 收運點 id、時間 | ETA 結果（見下）；沒座標／`suspect`／不存在 → 空 | 待定 |
| eta | `estimate_many` | 多個收運點 id、時間（評分用：可限制歷史截止日、關掉歷史或即時、`redetect_today` 用 `at` 以前的 GPS 重新判斷今天的到點） | 每點的 ETA 結果，一次查完（推薦用） | 待定 |
| recommendation | `recommend` | 位置、時間、可選的「最晚幾點」 | 排序後的推薦＋備案＋理由 | 待定 |
| agent | `chat` | 使用者訊息、位置 | 文字回答＋引用的工具結果（設計：`docs/specs/2026-12-08-chat-design.md`） | 待定 |

**ETA 結果固定格式（最重要的一個合約）：**

| 欄位 | 意思 |
|---|---|
| `status` | `live`（用即時 GPS）／`historical`（沒有可用 GPS，用過去到達時間）／`schedule_only`（只有表定時間）／`stale`（GPS 太舊）／`passed`（車已經過了）／`maybe_passed`（車可能已經過了，不確定）／`no_data` |
| `eta` | 預計到達時間；`no_data` 時為空 |
| `eta_low`、`eta_high` | 可能範圍（不確定性） |
| `method` | 用了哪個方法：`schedule`、`historical_avg`、`delay_shift`（今天遲到修正，取代原本的 `distance_speed`，2026-12-07） |
| `data_time` | 用到的 GPS 資料時間 |
| `scheduled_start`、`scheduled_end` | 表定時段（一定附上，但**不等於**實際到達） |
| `seen_at` | 只有 `maybe_passed` 且是「看到車提早經過」才有：今天看到車經過的時間；其他為空 |

**各狀態怎麼填（架構師決定；2026-11-24 改成「即時 → 歷史 → 表定」）：**

| `status` | 什麼時候 | `eta_low` / `eta` / `eta_high` |
|---|---|---|
| `live` | 負責車輛 15 分鐘內有 GPS，且這台車今天已經過別的點、算得出「今天遲到多少」 | 平常時間（歷史，沒有就表定）整段往後推今天的遲到，`method = delay_shift`，`data_time` = 最新 GPS 時間 |
| `historical` | 沒有可用 GPS，但這個點**同一個星期幾**有足夠的過去到達紀錄（`stop_arrivals`，預設至少 3 筆、最近 8 週，放設定檔） | 過去到達時刻的平均／最早／最晚，`method = historical_avg` |
| `schedule_only` | 沒有可用 GPS，也沒有足夠的歷史紀錄 | 時段中點；範圍 = `scheduled_start` + P10 偏差 ～ `scheduled_end` + P90 偏差（開發段實測，放設定檔），`method = schedule` |
| `stale` | 車今天有 GPS，但最後一筆超過 15 分鐘 | 有足夠歷史 → 同 `historical`；沒有 → 同 `schedule_only`。用 `method` 分辨，`data_time` = 最後一筆 GPS 時間，回應要標「GPS 過期」 |
| `passed` | `stop_arrivals` 有今天的到點紀錄（且 `evidence_at` ≤ 現在），而且不符合下一列的條件；或現在已超過表定結束 +45 分仍沒看到車（`at` > `eta_high`） | 都為空，推薦排除 |
| `maybe_passed` | A：今天看到一次經過，這個點是「常繞回來的點」（`stop_arrivals.early_pass_at` 習慣），經過時間 < 表定開始 −10 分，而且 `at` ≤ 表定結束 +45 分。B：今天沒看到經過，`at` > `eta_high` 而且 `at` ≤ 表定結束 +45 分 | A：`at` ≤ 基準的 `eta_high` 時照給 `eta`／範圍（車可能回來的時間），有 `seen_at`；B 和 A 超過 `eta_high` 時都為空。推薦排除 |
| `no_data` | 今天沒有一般垃圾時段，或今天是國定假日 | 都為空，推薦排除 |

判斷順序（2026-12-10 改）：`no_data` → 今天看到經過：常繞回來的點且提早經過且 `at` ≤ 表定結束 +45 分 → `maybe_passed`，其他 → `passed` → 沒看到經過：算基準（`live` 用平移後的 `eta_high`）；`at` > `eta_high` 時，≤ 表定結束 +45 分 → `maybe_passed`，超過 → `passed` → `stale` → `historical` → `schedule_only`。完整規則見 `docs/specs/2026-12-08-eta-maybe-passed-design.md` §5.2（原順序：`docs/specs/2026-12-07-eta-design.md` §4.4）。

84004 只有時段、沒有收運點在路線上的順序，所以 v1 不推算順序；`passed` 只靠到點紀錄和 `eta_high`，而且證據不夠時先回 `maybe_passed`，到表定結束 +45 分才說 `passed`。用 `eta_high` 而不是表定結束，是因為很多時段開始＝結束，車又常晚到，表定時刻一過就判「過了」會誤判（架構師決定 2026-12-07）。

**歷史資料不能偷看未來：** 算 `at` 那天的歷史平均，只能用 `at` **那天以前**的到達紀錄。做 ETA 評估時，歷史平均只能用開發段的資料（`DESIGN.md` §8.1）。

**推薦規則（v1）：**

```text
slack = eta_low − (現在 + 步行時間) − 安全緩衝
```

- 用 `eta_low`（最早可能到）而不是 `eta`，偏保守，避免推薦「可能趕不上」的點。
- `slack ≥ 0` → 可行；排序先看可行，再看步行時間短、資料新。
- `status` 是 `stale`／`historical`／`schedule_only` 的點要標「風險較高」（`risks` 分別加 `gps_stale`、`historical_only`、`schedule_only`），`passed` 和 `maybe_passed` 的點直接排除（`maybe_passed` 之後如果要推薦「可能回來」的點，要另外評估趕上率）。
- 至少回 1 個主推薦 + 最多 2 個備案；全部不可行時明說，不硬推。
- 安全緩衝預設 3 分鐘，放設定檔（架構師之後可調）。

## 5. 資料表

| 資料表 | 用途 | 重要欄位 | 負責人 |
|---|---|---|---|
| `collection_stops` | 收運點 | `id`、`area`、`village`、`caption`、`task_type`、`car_licence`、`geom`（Point, 4326）、`geocode_source`（local／tgos／manual）、`geocode_level`（exact／approx_*） | 待定 |
| `collection_schedules` | 每週時段（把 84004 的 `d1`～`d7` 攤平） | `stop_id`、`day_index`（1–7，84004 原始值）、`kind`（general／recycle）、`start_time`、`end_time` | 待定 |
| `vehicle_observations` | GPS 紀錄 | `car`、`observed_at`、`collected_at`、`geom`、`speed`、`source`（api／historical）、`raw`（JSONB） | 待定 |
| `stop_arrivals` | 由 GPS 推出的「實際到點」，ETA 的歷史與評估用 | `stop_id`、`car`、`service_date`、`arrived_at`、`method`（`interpolated`）、`evidence_at`（證明到點的那筆 GPS 時間；估 `at` 時只能用 `evidence_at` ≤ `at` 的紀錄）、`early_pass_at`（可空：同一天、到點前 10 分鐘以上的另一次算數經過，用來判斷「常繞回來的點」） | 待定 |

- 時間一律存 `timestamptz`，對外輸出 ISO 8601 含 `+08:00`。
- `day_index` 轉成星期幾由設定決定。**已確認 `d1`～`d7` = 星期一～日**（2026-11-24 用 GPS 驗證，見 `docs/research/opendata-api-check.md` §10.1）。這樣匯入不用等結論。
- **84004 版本鎖定（架構師決定）：** v1 只用一份 84004，下載日期和 sha256（檔案指紋）記在 `docs/research/geocoding-local-match-trial.md`。收運點的身分是「在這份檔案裡排第幾筆」（`source_index`），換版本會錯位，所以要換就整批重建。
- `vehicle_observations` 用 (`car`, `observed_at`) 去重。
- 空間查詢靠 `geom` 的 GiST 索引。
- 沒有座標的收運點（約 874 筆）照樣存，`geom` 為空，查詢時自動排除，等 TGOS 補。**不擋 Demo。**
- **座標品質（架構師決定）：** `approx_*` 的點照常推薦，但回應附 `geocode_level`，App 標「位置為近似」。試跑中離所寫里別超過 3 km 的 81 筆，先標 `geocode_level = suspect` 並排除，人工確認後再放回。

## 6. API（v0，第 1 週和前端一起定）

> 每支 API 的參數、回應欄位、範例和錯誤格式，看 `docs/architecture/api-reference.md`。

| API | 用途 | 第一版來源 | 負責人 |
|---|---|---|---|
| `GET /health` | 服務與資料狀態（最新 GPS 時間） | — | 待定 |
| `GET /stops/nearby?lat=&lon=&radius=` | 附近收運點 | gis | 待定 |
| `GET /stops/{id}` | 單一收運點的每週時段 | gis | 待定 |
| `GET /stops/{id}/eta?at=` | 單一收運點今天的 ETA（格式同 §4「ETA 結果」） | eta | 待定 |
| `POST /recommendations` | 推薦 | recommendation | 待定 |
| `GET /routes/walk?from_lat=&from_lon=&to_lat=&to_lon=` | 步行路線，回解碼好的座標陣列（`[lon, lat]`） | gis | 待定 |
| `POST /chat` | LLM 對話（Claude tool calling，設計：`docs/specs/2026-12-08-chat-design.md`） | agent | 待定 |

- **API 分工（原則：架構師決定 2026-11-22；實際負責人待定，之後重新分配）：** 每支 API 由一個人負責，從 HTTP 到背後的模組和測試整條做完。架構師第 1 週先把全部規格（`schemas.py`）和假資料定好；之後各自把自己那幾支換成真的。規格要改，先告訴架構師，因為做 App 的人也在用。
- `/stops/{id}/eta` 讓 ETA 不用等推薦做完，就能自己測、自己 Demo；App 也能在收運點詳細頁直接顯示。

- 規格寫在 `backend/app/api/schemas.py`，FastAPI 自動產生 `/docs`（OpenAPI）頁面給前端看。
- 第 1 週 API 先回**固定假資料**，前端照規格開工。
- 錯誤格式統一：`{"error": {"code": "...", "message": "..."}}`。參數不合法 → 422 `validation_error`（`message` 只寫欄位和規則，**不回傳使用者送來的值**，因為可能是位置）；找不到 → 404，例如 `stop_not_found`、`not_found`。
- `/chat` 加簡單次數限制（例如每分鐘 10 次），避免 Demo 時燒錢。
- **可指定時間（架構師決定）：** `/stops/nearby`、`/stops/{id}/eta`、`/recommendations`、`/chat` 都接受可選參數 `at`（ISO 8601；沒寫時區就當臺北時間）。沒給就用現在。API 輸出的時間一律是 `+08:00`。所有模組的函式都把「現在」當參數傳進去，**不在模組裡直接讀系統時鐘**。這樣晚上或週日也能用歷史資料 Demo，測試也好寫。

## 7. 主要流程

### 7.1 推薦

```mermaid
sequenceDiagram
    participant App
    participant API as api
    participant R as recommendation
    participant G as gis
    participant E as eta
    App->>API: POST /recommendations（位置、時間）
    API->>R: recommend()
    R->>G: find_nearby_stops()
    R->>G: walk_times()（一次算多點）
    R->>E: estimate()（每個候選點）
    R-->>API: 推薦 + 備案 + 理由 + 資料時間
    API-->>App: JSON
```

### 7.2 GPS 收集（worker）

每 5 分鐘（對齊每小時的 :02、:07、:12…，啟動時先跑一輪）：呼叫 83558 API（timeout 10 秒，不重試）→ 用 `parse_observation` 驗證欄位與座標範圍 → 去重寫入 `vehicle_observations`（`source='api'`）→ 重算今天（台北時間）的 `stop_arrivals`。寫 GPS 和重算到點在同一個交易，出錯整輪 rollback，所以 api 不會讀到到點的空窗。失敗只記一行 log（不記座標、地址、DB 錯誤全文）並等下一輪；跑太久就跳到下一個對齊時間，不疊著跑、不補跑。資料過期由 `/health` 的 `latest_gps_at` 看出（不另做「連續失敗 3 次」計數）。程式在 `backend/app/modules/ingestion/worker.py`，設計見 `docs/specs/2026-12-11-gps-worker-design.md`。

### 7.3 降級

| 狀況 | 怎麼辦 |
|---|---|
| Valhalla 失敗或太慢（>5 秒） | 步行改用「直線距離 × 1.3 ÷ 1.2 m/s」，標 `fallback` |
| 某車 GPS 超過 15 分鐘沒更新 | ETA `status = stale`，改用歷史資料；沒有歷史才用表定時間 |
| GPS 新，但這台車今天還沒經過任何點 | 算不出今天遲到，退回 `historical`／`schedule_only` |
| 完全沒有 GPS | 有歷史 → `historical`，回答說明「依過去到達時間估計」；沒有歷史 → `schedule_only`，說明「只有表定時間」 |
| Claude API 失敗 | `/chat` 回錯誤；`/recommendations` 不受影響 |

（數字 1.3、1.2 m/s、15 分鐘、5 秒都是起始值，放設定檔，之後依實測調整。）

## 8. 分工與 4 週里程碑

**負責人：待定（之後重新分配）。** 架構師（決定與核准）= RyanYeh57；其他分工待定。

| 週 | App | 推薦與對話、整合 | 找點、步行、部署主機 | GPS 與 ETA |
|---|---|---|---|---|
| **1** | App 骨架、地圖顯示底圖、照 `/docs` 接假資料；App 設定頁可改後端網址 | 骨架、Docker Compose、`schemas.py`、假資料 API | 資料表 + 匯入 84004 與座標；**在部署主機上裝好 Docker 與 Cloudflare Tunnel** | GPS 收集搬到部署主機；匯入歷史 GPS；**用歷史 GPS 確認 `d1`～`d7` 是不是星期一到日**（匯入不用等；第 2 週推薦前要有結論） |
| **2** | 附近點列表、地圖標點、推薦畫面 | `recommend` 真邏輯 + 測試；串接前端 | `find_nearby_stops`、`walk_times`（Valhalla + 降級） | 到點判斷 → `stop_arrivals`；Schedule Baseline |
| **3** | 步行路線畫線、資料時間與風險標示 | `/chat` + Claude tool calling | worker 進 Docker；`walk_route`；Tunnel 網址給前端實機測試 | 即時 ETA（歷史平均、距離／速度）+ 新鮮度 |
| **4** | 對話畫面、Demo 彩排 | 整合、文件、Demo 腳本；**Demo 前檢查 84004 有沒有新版本**（`DESIGN.md` §11 第 11 點） | Demo 備援資料、修 bug | ETA 評估（MAE、RMSE、趕上率），只寫真的跑出來的數字；只用測試段資料（`DESIGN.md` §8.1） |

**每週五**：大家把分支合進 `main`，跑一次「App → 後端 → 資料庫」整條流程。

**時間不夠時先砍：** `/chat`（App 改用按鈕）→ 進階 ETA → Valhalla（改直線粗估）。**不能砍：** 附近收運點、推薦、資料時間與風險標示。

## 9. 技術細節（我的建議，架構師確認）

| 項目 | 建議 | 為什麼 |
|---|---|---|
| 新增套件 | SQLAlchemy 2.0、GeoAlchemy2、Alembic、psycopg 3、httpx、anthropic、pytest | 都是 FastAPI + PostGIS 最常見的組合；**屬於新增依賴，確認後才裝** |
| 同步或非同步 | 先用同步（sync） | 4 週內好寫好除錯；查詢量是 Demo 等級 |
| 排程 | worker 用簡單的迴圈 + sleep | 不用另外裝排程套件（KISS） |
| 資料庫映像檔 | `postgis/postgis` 官方映像，版本開工時鎖定 | 一行啟動 |
| Claude 模型 | 寫在設定檔，開工時到官方頁面確認模型 ID 與價格 | 之後換模型只改設定 |
| 測試 | 每個模組的 service 都有單元測試；外部 API 全部 mock | `AGENTS.md` §7 |

## 10. 留給實作者決定的事

- 各模組內部怎麼拆檔案、函式命名細節。
- ORM model 的實際寫法、索引名稱。
- 假資料的內容（只要符合 `schemas.py`）。
- 「到點判斷」的半徑與停留條件（依資料抽樣決定，寫進 `docs/research/`）。
