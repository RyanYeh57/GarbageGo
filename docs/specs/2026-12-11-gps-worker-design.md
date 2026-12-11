# 即時 GPS 收集 worker

> **日期：** 2026-12-11
> **狀態：** 設計已確認（2026-12-11）；已實作並實跑驗收（Verified，2026-12-11，計畫 `docs/plans/2026-12-11-gps-worker.md`）
> **對應：** `DESIGN.md`（GPS 收集 worker：Planned）；工作清單 `docs/plans/2026-11-25-work-items.md` A6；`docs/architecture/backend-architecture.md` §「GPS 收集 worker」；`docs/specs/2026-12-07-eta-design.md`；`docs/specs/2026-12-08-eta-maybe-passed-design.md`；資料來源 `docs/research/opendata-api-check.md`

## 1. 要做什麼、為什麼

本機資料庫最新的 GPS 停在 **2026-11-19**。即時收集的程式還沒做，所以 ETA 只能用舊資料，**Demo 時看不到即時的垃圾車**。

這次做一個一直開著的 worker：每 5 分鐘抓一次台中市所有垃圾車的位置，存進資料庫，並重算今天的到點紀錄。這樣 ETA 才會回 `live`、`passed`、`maybe_passed` 這些用到今天資料的狀態。

**成功的樣子：** worker 在 Docker 裡開著，收運時段內每 5 分鐘有新的 GPS 進資料庫；`/health` 的 `latest_gps_at` 跟現在差不到 15 分鐘；問一個正在收運的點，ETA 用的是今天的資料。

## 2. 目標、不做、絕對不行

| 類別 | 內容 |
|---|---|
| **目標** | 每 5 分鐘抓 83558 API → 檢查 → 寫 `vehicle_observations`（`source='api'`）→ 重算今天的 `stop_arrivals` |
| **目標** | 在 `docker-compose.yml` 加 `worker` 服務，掛掉會自己重開 |
| **目標** | 一輪失敗不影響下一輪，也不影響 `api` |
| **不做** | 部署主機（工作清單 A 區其他項目，另外處理） |
| **不做** | `/health` 的「連續失敗 3 次」計數：`latest_gps_at` 已能看出資料過期 |
| **不做** | `/health` 過濾未來時間（工作清單 H2，另外處理） |
| **不做** | 匯入舊收集程式的 `garbage.db`（工作清單 A3，另外處理） |
| **不做** | 補抓錯過的資料：API 只有最新一筆，錯過就補不回來 |
| **絕對不行** | 失敗時連續重試、轟炸政府 API |
| **絕對不行** | 在 log 裡記精確位置（`AGENTS.md` §9.4） |
| **絕對不行** | 讓 `api` 讀到「今天的到點被刪了、新的還沒寫」的空窗 |
| **絕對不行** | 把舊 GPS 說成即時（`AGENTS.md` §9.2）：沿用現有 `live_gps_max_age_min = 15` 的判斷，不改 |

## 3. 限制

- **資料來源：** 台中 83558，`https://newdatacenter.taichung.gov.tw/api/v1/no-auth/resource.download?rid=c923ad20-2ec6-43b9-b3ab-54527e99f7bc`。不用 API Key。每次回約 660 台車各自的**最新一筆**，沒有歷史。實測約每 5 分鐘（:00／:05／:10…）更新一次快照，抓到時已慢約 2 分鐘（中位數 123 秒）。平台寫「每 10 分鐘」，不是正式保證。Rate limit 沒有公開。
- **資料品質：** 曾回空陣列；有 `time` 比抓取時間舊一天以上的；有比現在晚 15 秒的；0.24% 座標在台中範圍外（`opendata-api-check.md` §10）。
- **只有電腦開著才收得到。** 關機、斷網那段永遠補不回來。
- **時段不跨午夜：** 目前 `collection_schedules` 最晚結束 21:55，加上 GPS 搜尋 +90 分是 23:25，不會跨到隔天。所以 worker 只重算「今天」。
- 「舊一天以上」和「比現在晚」的 `time` **這次不另外過濾**，照 `parse_observation` 現有規則存（未來時間由工作清單 H2 處理）。
- 不引入排程套件（`backend-architecture.md`：迴圈＋等待即可）。用既有的 `httpx`，不加新依賴。

## 4. 做法

### 4.1 考慮過的做法

| 做法 | 優點 | 缺點 | 決定 |
|---|---|---|---|
| **A. 獨立的 `worker` 服務（同一份程式碼，另一個程序）** | `api` 掛掉不影響收集，反之亦然；架構文件已定這個做法 | 多一個容器 | **採用** |
| B. 放進 `api` 的背景工作（FastAPI lifespan） | 少一個容器 | `api` 重啟或多個 worker process 會重複抓、互相影響 | 不採用 |
| C. 主機的排程（cron／Windows 工作排程器）每 5 分鐘跑一次指令 | 不用常駐程式 | 每台主機設定不同，不在 Docker 裡，難搬家 | 不採用 |

重算到點也比較過兩種：每輪**整天重算**（沿用 `detect_arrivals`，和回補、評分用同一段 SQL）或**只算新增的部分**。採用整天重算：結果和回補一定一樣，一天約 1.4 秒（46 天回補 63.1 秒），5 分鐘一輪綽綽有餘。

### 4.2 每一輪

1. **抓：** `GET` 83558 URL，timeout 10 秒，不重試。HTTP 錯誤、逾時、不是 JSON、不是陣列 → 這輪失敗。
2. **檢查：** 每筆用既有的 `parse_observation`（缺欄位、時間壞、座標超出範圍 → 丟掉）。
3. **寫 GPS：** 用既有的 `insert_observations(session, obs, collected_at=這輪開始抓的時間, source="api")`。重複的 `(car, observed_at)` 自動略過。
4. **重算今天的到點：** `detect_arrivals(session, 今天, 今天)`。「今天」用台北時間。
5. **3 和 4 同一個交易，最後才 commit。** Postgres 的讀取在 commit 前看得到舊的到點紀錄，所以 `api` 不會看到空窗。任何一步出錯 → rollback，這輪失敗。
6. **空陣列：** 不算錯，寫入 0 筆，照樣重算到點（沒有新資料，結果不變）。
7. **log 一行：** 時間、抓到幾筆、丟掉幾筆、新增幾筆、今天到點幾筆、花幾秒。失敗時記錯誤類型和簡短原因。**不記座標、地址（`location`）、原始回應。**

### 4.3 什麼時候跑

- 對齊時鐘：每 5 分鐘的第 2 分鐘整（:02、:07、:12…），因為 API 的快照大約在 :00／:05 出、慢 2 分鐘。
- 這輪跑完，算出「下一個對齊時間」再等。跑太久超過下一個時間，就直接跳到再下一個，**不疊著跑、不補跑**。
- 一啟動就先跑一輪，再開始對齊。
- 收到停止訊號（`docker compose stop`）時，等這輪跑完或在等待中直接結束。

### 4.4 失敗怎麼辦

| 情況 | 處理 |
|---|---|
| 抓不到（逾時、HTTP 錯、壞 JSON） | log，這輪結束，等下一輪 |
| 資料庫錯（連不上、SQL 錯） | rollback，log，等下一輪 |
| 啟動時設定錯（例如沒有 `DATABASE_URL`） | 直接結束，讓 Docker 重開 |
| worker 比 `api` 先起來、資料表還沒 migrate | 那輪資料庫錯，下一輪再試（`api` 啟動時會跑 `alembic upgrade head`） |

一輪的錯誤不讓程式結束。

### 4.5 設定

加到 `Settings`（`backend/app/core/config.py`），有預設值，不用改 `.env`：

| 設定 | 預設 |
|---|---|
| `gps_api_url` | 上面的 83558 URL |
| `gps_poll_every_min` | 5 |
| `gps_poll_offset_min` | 2 |
| `gps_fetch_timeout_s` | 10 |

資料庫用容器裡的 `DATABASE_URL`（跟 `api` 一樣）。

### 4.6 程式和 Docker

- 新檔 `backend/app/modules/ingestion/worker.py`，入口 `python -m app.modules.ingestion.worker`。
- `docker-compose.yml` 加：

  ```yaml
  worker:
    build: ./backend
    command: python -m app.modules.ingestion.worker
    restart: unless-stopped
    env_file: .env
    depends_on:
      db:
        condition: service_healthy
  ```

  `command` 蓋掉 Dockerfile 的 `CMD`，所以 worker **不跑** `alembic`，migrate 只由 `api` 做。
- 抓取用 `httpx.Client`，測試時可以換成 `httpx.MockTransport`（跟 `gis/valhalla.py` 一樣的寫法）。

### 4.7 換掉舊的收集程式

舊的收集程式（SQLite `garbage.db`＋cron）在 repo 外。**先確認新 worker 穩定寫入，再停舊的**（`docs/plans/2026-11-22-week1-backend-foundation.md` 原則）。停不停由使用者決定，不在這次程式範圍。

## 5. 測試

**單元／整合測試（pytest，用測試資料庫，不連真的 API）：**

| 測試 | 驗證 |
|---|---|
| 對齊時間 | 10:00:00 → 10:02；10:02:00 → 10:07；10:06:59 → 10:07；跨小時 10:58 → 11:02 |
| 跑太久 | 這輪從 10:02 跑到 10:08 → 下一次 10:12，不是 10:07 |
| 抓取成功 | 假回應 3 筆（1 筆座標壞）→ 寫入 2 筆，`source='api'`，`collected_at` 是這輪時間 |
| 重複資料 | 同樣的回應跑兩輪 → 第二輪新增 0 筆 |
| 重算到點 | 假 GPS 經過某點 → 這輪後 `stop_arrivals` 有今天那筆 |
| 失敗不留半套 | 寫 GPS 後重算到點時出錯 → GPS 和到點都 rollback |
| 抓取失敗 | 逾時、HTTP 500、壞 JSON、非陣列 → 這輪失敗、不寫資料庫、程式不結束 |
| 空陣列 | 寫入 0，不算失敗 |
| log 不洩漏位置 | 成功和失敗的 log 都不含座標或 `location` 文字 |

**實跑驗收（Docker，在收運時段，例如 17:00–21:00）：**

1. `docker compose up -d --build` 後，`worker` 狀態 running，log 每 5 分鐘一行。
2. 跑滿 30 分鐘：至少 3 輪新增 > 0 筆 `source='api'`，而且 `max(observed_at)` 一直往前走。（「每 5 分鐘一份快照」是推定、沒正式驗證過；API 若其實 10 分鐘才更新，一半的輪次會新增 0 筆，這不算錯。）
3. `/health` 的 `latest_gps_at` 跟現在差 ≤ 15 分鐘（跟 `live_gps_max_age_min` 一樣）。
4. 今天的 `stop_arrivals` 筆數隨時間增加。
5. 找一個剛有車經過的點問 `/stops/{id}/eta`，回的是用今天資料的狀態（`live`、`passed` 或 `maybe_passed`），不是 `stale`。
6. 停掉 `api`，worker 照樣寫入；停掉 `worker`，`api` 照樣回答。

## 6. 要更新的文件

`DESIGN.md`（worker 狀態、changelog）、`docs/architecture/backend-architecture.md`（worker 段落改成實際做法）、`README.md`（怎麼啟動 worker、怎麼看 log）、`docs/plans/2026-11-25-work-items.md`（A6 狀態）。

## 7. 留給實作的人決定

- log 格式（沿用專案現有 logging 設定即可）。
- 停止訊號的處理細節。
- 對齊時間函式的命名和放在哪。
