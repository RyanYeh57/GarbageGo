# GarbageGo — System Design Document

> **Version:** v1.0（期末版）  
> **Status:** 系統已實作並上線；各模組驗證程度見 §13  
> **Last Updated:** 2026-12-22  
> **Project Type:** Domain AI Agent / AIoT / GIS / ETA Prediction  
> **Scope:** 臺中市垃圾清運收運點查詢與到點可行性推薦  
> **線上版:** <https://garbagego.anjyue.com>

**怎麼讀這份文件：**

| 想知道 | 看哪裡 |
|---|---|
| 要解決什麼問題、有什麼需求 | §1、§2 |
| 系統長什麼樣、有哪些元件 | §3 |
| 資料從哪來、怎麼流動 | §4 |
| 怎麼決定推薦哪一站（演算法） | §5 |
| 怎麼估垃圾車幾點到、LLM 做什麼（AI Model） | §6 |
| 用了哪些清運領域知識 | §7 |
| 實驗怎麼做、結果如何 | §8 |
| 限制與未來工作 | §11 |
| 設計對應到哪支程式、怎麼執行和驗證 | §12 |

## 1. Project Overview

### 1.1 Background

臺中市多數家戶垃圾要由居民親手交給垃圾車。車在每個收運點只停一下子，錯過就要等下一次。使用者需要在垃圾車抵達前走到適合的收運點，單純知道「最近的收運點」或「垃圾車預估抵達時間」，不一定能判斷現在出發是否來得及。

GarbageGo 整合垃圾車 GPS、收運點資料、GIS 空間分析、ETA 估計與步行時間，推薦來得及的收運點，並附上理由、風險與備案。

### 1.2 Core Research Question

> **使用者現在應該前往哪一個收運點，才最可能趕上垃圾車？**

### 1.3 Goals

1. 理解使用者的自然語言查詢與位置需求。
2. 搜尋附近且符合清運條件的候選收運點。
3. 估計垃圾車抵達候選點的時間，以及使用者到達該點的步行時間。
4. 根據時間餘裕、資料新鮮度及預測不確定性評估可行性。
5. 推薦適合的收運點，並在必要時提供備案。
6. 以地圖及繁體中文說明推薦理由與資料限制。

### 1.4 Non-Goals

- 不保證垃圾車準時抵達，也不提供秒級即時定位。
- 不提供推播或接近通知。
- 不使用 Deep Learning 模型；ETA 用可解釋的統計方法（§6）。
- 不以 LLM 自行推測 GPS、步行時間或 ETA。
- 只算步行，不算騎車或開車。

### 1.5 Contributions

1. **從稀疏 GPS 偵測到點：** 沒有官方到點紀錄，用約 5～10 分鐘一筆的 GPS 內插出每一站的到點時間（§6.4）。
2. **會說「不確定」的 ETA：** 三層估計，附時間範圍與狀態；證據不夠時回 `maybe_passed`，不硬說「已經過了」（§6.5）。
3. **以「來不來得及」推薦，不以「最近」推薦：** 測試段趕上率 99.9%，直線最近 93.6%（§8.5，含重要限制）。
4. **數字都來自引擎的 LLM Agent：** Claude 只負責理解問題與說明，時間、地點、步行時間都由工具查出（§6.6）。

和既有服務、文獻的比較見 [`docs/proposal/03c-research-gap.md`](docs/proposal/03c-research-gap.md)。

## 2. User Scenarios & Requirements

### 2.1 Primary Scenario

**使用者提問：**「我現在附近哪裡可以丟垃圾？」

1. 使用者授權定位，或自己在地圖上選出發位置。
2. 查詢附近候選收運點及其清運時段。
3. 估計垃圾車到每個候選點的 ETA。
4. 排除已經過了、可能過了、今天沒收的點，再算步行時間。
5. 計算時間餘裕並判斷可行性。
6. 輸出 1 個主推薦、最多 2 個備案，附理由、風險與資料時間。

### 2.2 Alternative Scenarios

- **垃圾車已離開：**排除該點，推薦其他還趕得上的點。
- **GPS 過期或缺失：**改用歷史紀錄或表定時間，並標示風險（`stale`、`historical`、`schedule_only`）。
- **使用者未授權定位：**可在地圖上自己選出發位置。不支援用地址搜尋。
- **沒有可行候選點：**明確告知沒有確定趕得上的點，不製造虛假的推薦。
- **晚一點才出發：**在問答說「今天 19:00 出發」，系統從那個時間開始算；趕不上時會說最晚幾點要出發。
- **國定假日：**停止沿街收運，直接說明並請使用者查環保局的假日定點班表。

### 2.3 Functional Requirements

| ID | Requirement | Status |
|---|---|---|
| FR-01 | 自然語言查詢及意圖辨識 | Implemented / Verified（部分）：`POST /chat` |
| FR-02 | 使用者位置輸入與權限處理 | Implemented / Unverified：網頁與 App 選出發位置 |
| FR-03 | 附近收運點 GIS 查詢 | Implemented / Verified（部分）：`GET /stops/nearby` |
| FR-04 | 清運路線、時段與車輛資料整合 | Verified：84004 時段＋83558 GPS |
| FR-05 | 垃圾車到點 ETA 估計 | Implemented / Verified：`GET /stops/{id}/eta` |
| FR-06 | 使用者步行時間估計 | Implemented / Verified（部分）：Valhalla，失敗改直線粗估 |
| FR-07 | 候選點可行性評分與推薦 | Implemented / Verified（部分） |
| FR-08 | 替代收運點搜尋 | Implemented / Verified（部分）：推薦附最多 2 個備案 |
| FR-09 | 地圖與文字結果呈現 | 網頁版 Implemented / Verified（部分）；Android App Implemented / Unverified |
| FR-10 | 資料更新時間與不確定性提示 | Implemented / Verified（部分）：ETA 回 `eta_low`／`eta_high`、`data_time`、`status` |

### 2.4 Non-Functional Requirements

| 需求 | 怎麼做到 |
|---|---|
| **Correctness**：分清楚預定、估計與實際時間 | ETA 回傳同時附表定時段、估計範圍、狀態與 GPS 資料時間 |
| **Explainability**：推薦可追溯 | 每筆推薦附 `reason`、`risks`、`slack_s`；問答附 `tool_results`（畫面上的「回答依據」） |
| **Resilience**：外部服務失敗時降級 | 見 §3.5 |
| **Privacy**：定位只用在必要範圍 | 後端不存使用者位置；log 不記座標；座標不送給 Claude。網頁把出發位置存在分頁的 `sessionStorage`，關掉就清除。算步行時，出發點座標會送到 Valhalla 伺服器 |
| **Maintainability**：職責清楚、可替換 | 模組只透過 `service.py` 互相呼叫；Valhalla 網址可用環境變數換掉 |
| **Testability**：可用固定資料驗證 | 「現在時間」一律當參數傳入，可用 `at` 重播歷史資料 |

## 3. System Architecture

> **Status:** Implemented。模組化單體（Modular Monolith）+ PostgreSQL/PostGIS，2026-11-22 決定（§10）。
>
> 詳細版：[`docs/architecture/backend-architecture.md`](docs/architecture/backend-architecture.md)。早期草稿：[`docs/architecture/modular-monolith.md`](docs/architecture/modular-monolith.md)。

```mermaid
flowchart TD
    U[網頁版 / Android App] --> API[FastAPI：7 支 API]
    API -->|/chat| A[LLM Agent：Claude + 3 個工具]
    API -->|/recommendations| R[Recommendation Engine]
    API -->|/stops、/routes/walk| G[GIS Engine]
    API -->|/stops/id/eta| E[ETA Engine]
    A -->|recommend_stops| R
    A -->|nearby_stops、day_schedule| G
    A -->|nearby_stops、day_schedule| E
    R --> G
    R --> E
    G --> V[Valhalla 步行路網]
    G --> DB[(PostgreSQL + PostGIS)]
    E --> DB
    OD1[84004 收運點與時段] -->|匯入一次| DB
    OD2[83558 垃圾車 GPS] -->|每 5 分鐘| W[GPS Worker]
    W -->|GPS + 今天的到點| DB
```

**最重要的一條規則：LLM 負責理解，引擎負責計算。** Claude 只能透過工具拿到引擎算好的結果，不能自己產生時間、地點或距離。推薦、ETA、地圖都不經過 LLM，所以 Claude 壞掉時，這些功能照常可用。

### 3.1 Module Responsibilities

| Module | Responsibility | Boundary / Notes | Status |
|---|---|---|---|
| LLM Agent | 意圖理解、工具調用、結果說明 | 不直接捏造 GIS / ETA 數值 | Implemented / Verified（部分） |
| Data Acquisition | 匯入收運點與歷史 GPS、每 5 分鐘收即時 GPS | 驗證時間、座標、欄位；GPS 保留原始 JSON | Verified |
| GIS Engine | 附近收運點、步行時間與路線 | 用路網算步行；失敗才用直線粗估並標示 | Implemented / Verified（部分） |
| ETA Engine | 偵測到點、估計到點時間與狀態 | 一定附範圍；不使用 `at` 之後的資料 | Implemented / Verified |
| Recommendation Engine | 計算可行性、排序、備案 | 不含 SQL，只呼叫 GIS 與 ETA | Implemented / Verified（部分） |
| Domain Knowledge / RAG | 檢索清運規則 | 規則直接寫進程式與設定（§7）；RAG 沒有做 | Planned |
| User Interface | 推薦、地圖、步行路線、問答 | 網頁版（React + Vite，`web/`）、Android App（Jetpack Compose + MVI，`android/`），地圖用 MapLibre | 網頁版 Implemented / Verified（部分）；Android Implemented / Unverified |

### 3.2 Architecture Direction

後端是**一個** FastAPI 應用程式，裡面分成 `ingestion`、`gis`、`eta`、`recommendation`、`agent` 五個模組。GPS 收集另外跑一個 `worker` 容器，用同一份程式碼。

| 為什麼這樣選 | 說明 |
|---|---|
| 不拆微服務 | 組員少、時間短；一個程式比較好部署和除錯。模組邊界清楚，以後要拆也可以 |
| PostGIS | 「附近 500 公尺」這種查詢可以直接用 SQL 和空間索引做 |
| 歷史與即時 GPS 共用一張表 | 格式相同，評估和上線可以跑同一套到點規則 |

### 3.3 API

| API | 用途 | 模組 |
|---|---|---|
| `GET /health` | 服務狀態、最新 GPS 時間 | — |
| `GET /stops/nearby` | 附近收運點與今天時段（最多 50 點） | gis |
| `GET /stops/{id}` | 單一收運點的一週時段 | gis |
| `GET /stops/{id}/eta` | 單一收運點今天的 ETA | eta |
| `POST /recommendations` | 主推薦＋備案 | recommendation |
| `GET /routes/walk` | 步行路線 | gis |
| `POST /chat` | AI 問答 | agent |

欄位定義在 `backend/app/api/schemas.py`，說明見 [`docs/architecture/api-reference.md`](docs/architecture/api-reference.md)。

### 3.4 Deployment

一台 GCP VM（`e2-small`）跑 `docker-compose.yml`：`db`、`api`、`worker`、`web`、`tunnel-named`。VM 沒有開放任何入站的埠，對外只走 Cloudflare Tunnel。網頁和 API 同一個網域，由 `web` 容器（Caddy）把 `/api/*` 轉給後端。細節見 [`docs/architecture/deploy-gcp.md`](docs/architecture/deploy-gcp.md)。

### 3.5 Fallback

| 狀況 | 系統怎麼做 |
|---|---|
| Valhalla 失敗或超過 5 秒 | 步行改用「直線距離 × 1.3 ÷ 1.2 m/s」，標 `walk_fallback` |
| 車的 GPS 超過 15 分鐘沒更新 | ETA 標 `stale`，改用歷史，沒有歷史才用表定 |
| 完全沒有 GPS | 有歷史回 `historical`，沒有回 `schedule_only` |
| Claude 失敗或沒有 API Key | `/chat` 回 503，不編答案；其他 API 不受影響 |
| `/chat` 全站每分鐘超過 10 次 | 回 429 |
| 83558 API 失敗 | `worker` 記一行 log，等下一輪；資料多舊可從 `/health` 看出 |

## 4. Data Sources & Data Flow

### 4.1 Data Sources

| Source | 用途 | 實測結果 | Status |
|---|---|---|---|
| [臺中市垃圾車動態資訊（83558）](https://data.gov.tw/dataset/83558) | 車輛位置與時間 | 免 API Key；WGS84；平臺標示每 10 分鐘，實測推定約每 5 分鐘更新；只有每台車的最新位置 | Verified |
| [臺中市定時定點收運地點（84004）](https://data.gov.tw/dataset/84004) | 收運點與每週時段 | 20,090 點、29 區；只有文字地址，沒有座標；不定期更新 | Verified |
| 歷史 GPS（本組自己收集） | 到點偵測、ETA 歷史、評估 | 1,710,839 筆，2026-10-05～2026-11-19；官方不提供歷史 | Verified |
| 臺中市門牌資料、TGOS | 把地址變成座標 | 19,479／20,090 點有座標（97.0%），其中 263 點由 TGOS 補上；81 點可疑，不使用 | Implemented；座標未逐點人工核對 |
| Valhalla（OpenStreetMap 路網） | 步行時間與路線 | FOSSGIS 公開伺服器；可改成自架 | Verified（部分） |
| 環保局各區清運班表 PDF | 核對 84004 | 84004 的一般垃圾時段有 96.2% 能在 PDF 找到相同時段；中區（32.7%）、和平區（76.8%）差最多 | 只用來核對，不匯入 |

兩份 OpenData 的授權都是「政府資料開放授權條款－第 1 版」。詳細統計見 [`docs/research/opendata-api-check.md`](docs/research/opendata-api-check.md)、[`docs/research/geocoding-local-match-trial.md`](docs/research/geocoding-local-match-trial.md)。

### 4.2 Data Flow

**背景（每 5 分鐘，`worker`）：**

1. 抓 83558 快照，驗證時間、座標與欄位。
2. 用「車牌＋時間」去重，寫入 `vehicle_observations`。
3. 重算今天每一站的到點，寫入 `stop_arrivals`。和第 2 步在同一個交易，失敗就整輪取消。

**使用者要推薦時：**

1. App 送出位置與時間。
2. GIS Engine 找出附近最多 50 個收運點。
3. ETA Engine 一次估計全部候選點。
4. 排除不可能的點，留下最近的 10 個。
5. GIS Engine 用一次 Valhalla 呼叫算出 10 個點的步行時間。
6. Recommendation Engine 計算時間餘裕、排序，回傳主推薦與備案。

**使用者問 AI 時：** Claude 看問題 → 選工具 → 後端填入使用者位置與時間並執行上面的引擎 → 拿掉座標後交給 Claude → Claude 用中文說明。

### 4.3 Data Model

| 資料表 | 內容 | 重點欄位 |
|---|---|---|
| `collection_stops` | 收運點 | 地址、車牌、座標（`geom`）、座標品質（`geocode_level`） |
| `collection_schedules` | 每週時段 | `day_index`（1～7 = 星期一～日）、`kind`（一般垃圾／回收）、開始、結束 |
| `vehicle_observations` | GPS 紀錄 | 車牌、`observed_at`（車回報的時間）、`collected_at`（我們收到的時間）、座標、原始 JSON |
| `stop_arrivals` | 偵測出來的到點 | `arrived_at`、`evidence_at`（哪一筆 GPS 證明的）、`early_pass_at`（當天更早的一次經過） |

`evidence_at` 用來避免偷看未來：估計 `at` 時刻的 ETA，只能用 `evidence_at ≤ at` 的到點。

## 5. Core Decision Logic

### 5.1 Time Feasibility

對每個候選收運點 `s`：

```text
slack(s) = eta_low(s) − (出發時間 + walking_time(s)) − 3 分鐘
可行條件：slack(s) ≥ 0；使用者有給 deadline 時，還要 eta(s) ≤ deadline
```

- `eta_low(s)`：垃圾車**最早可能**抵達的時間。不用 `eta`，因為早到只是多等，晚到就錯過了。
- `walking_time(s)`：Valhalla 算的步行時間。
- **3 分鐘**：安全緩衝，吸收資料延遲與走路快慢（`recommend_buffer_s`，起始值，沒有用測試段調整）。
- `slack ≥ 0` 不等於保證能趕上。

**排序：**先比步行時間短，再比資料新（`live` → `stale` → `historical` → `schedule_only`）。排序**不考慮要等多久**，這是已知的取捨（§11.2）。

### 5.2 Recommendation Pseudocode

與 `backend/app/modules/recommendation/service.py` 的 `recommend()` 一致：

```text
01  INPUT: location, at, radius = 500 m, deadline（選填）, depart（選填）
02  start <- max(at, depart)；沒有 depart 就用 at
03  IF 今天是國定假日: RETURN 停收訊息
04  stops <- 半徑內最近的 50 個收運點，由近到遠
05  etas  <- ETA(stop, at) FOR EACH stop IN stops                    // §6.5
06  IF 全部都是 no_data: RETURN「附近今天沒有收一般垃圾的點」
07  open  <- stops 去掉 passed、maybe_passed、no_data
08  open  <- open 中 eta_low − start − 3 分 ≥ 0（且 eta ≤ deadline）的點  // 不用走路都來不及的先刪
09  picked <- open 中最近的 10 個
10  walks <- 一次 Valhalla 呼叫算出全部步行時間（失敗改直線粗估）
11  FOR EACH s IN picked:
12      slack <- eta_low(s) − start − walk(s) − 3 分
13      feasible <- slack ≥ 0 AND (沒有 deadline OR eta(s) ≤ deadline)
14      risks, reason <- 資料狀態、座標品質、步行方法、等待時間
15  ranked <- 可行的點，依 (步行時間, 資料新鮮度, id) 排序
16  IF ranked 是空的: RETURN「沒有確定趕得上的點」（有 depart 時，附最晚出發時間）
17  RETURN 主推薦 ranked[1]，備案 ranked[2..3]
```

第 8 步在挑 10 個點之前就先刪掉來不及的點，這樣近但來不及的點，不會把遠一點但來得及的點擠掉。

## 6. AI Model：ETA 與 LLM Agent

本系統的分析分兩塊：**ETA 用可解釋的統計方法**（§6.1～§6.5），**語言理解用大型語言模型**（§6.6）。沒有自己訓練機器學習模型。

### 6.1 ETA Methods

三層由上往下疊，有資料才用上一層：

| 層 | 方法 | 估計值 | 範圍（`eta_low`～`eta_high`） |
|---|---|---|---|
| 1 | **表定** `schedule` | 時段中點 | 開始 −9 分～結束 +9 分 |
| 2 | **歷史** `historical_avg` | 同一站、同一個星期幾、最近 8 週的平均到點時間（至少 3 筆） | 最早～最晚 |
| 3 | **今天遲到修正** `delay_shift` | 第 1 或第 2 層的時間，加上這台車今天的延誤 | 整段一起平移 |

- **−9／+9 分**是開發段 229,322 筆到點實測的 P10／P90，不是猜的（[`docs/research/eta-arrivals.md`](docs/research/eta-arrivals.md) §4）。
- **今天的延誤** = 這台車最近 60 分鐘內、最後 3 次到點的「實際 − 平常」的中位數。車的 GPS 要在 15 分鐘以內才算。
- 原本想用「距離 ÷ 速度」，2026-12-07 放棄：約 81% 的 GPS 點速度是 0，也不知道車接下來走哪條路。

### 6.2 Advanced Models（沒有做）

2026-12-15 決定期末不做機器學習 ETA，列為未來工作（§11.3）。以後要做的話，要先贏過現在的表定與歷史方法（測試段 MAE 5.0～5.4 分，§8.3）；也要注意答案本身是用 5～10 分鐘一筆的 GPS 偵測的，太小的進步可能量不出來。

### 6.3 Model Constraints

| 限制 | 怎麼遵守 |
|---|---|
| 不能偷看未來 | 歷史只用當天以前；今天的到點只用 `evidence_at ≤ at`；評估時每題重新偵測 |
| 分開調參數與打分數 | 依日期切開發段與測試段（§8.1） |
| 資料過期、缺失、假日要降級 | `stale`、`historical`、`schedule_only`、`no_data` |
| 輸出要有不確定性 | 每個估計附範圍、資料時間與狀態 |

### 6.4 Arrival Detection

官方沒有公布垃圾車實際幾點到，所以從 GPS 推算（`backend/app/modules/eta/arrivals.py`）：

```text
01  FOR EACH 今天有一般垃圾時段的收運點 s:
02      pings <- 負責 s 的車，在時段開始 −60 分～結束 +90 分的 GPS
03      把相鄰且間隔 ≤ 15 分鐘的兩筆 GPS 連成線段
04      FOR EACH 線段: 算離 s 最近的點，依比例內插經過時間
05      passes <- 距離 ≤ 100 m，而且經過時間在「開始 −30 分～結束 +45 分」內
06      arrival <- passes 中時間最接近表定時段的那次
```

2026-10-05～2026-11-19 共偵測到 **345,064 筆**到點；開發段到點與表定開始的差距，中位數約 0.9 分鐘。

### 6.5 ETA Status

與 `backend/app/modules/eta/service.py` 的 `estimate_many()` 一致：

```text
ETA(s, at):
01  IF 今天是國定假日，或 s 今天沒有一般垃圾時段: RETURN no_data
02  pass <- 今天已偵測到的到點（只用 at 以前的證據）
03  held <- pass 存在 AND s 是「常繞回來的點」
            AND pass 比表定開始早超過 10 分 AND at ≤ 表定結束 +45 分
04  IF pass 存在 AND NOT held: RETURN passed
05  base <- 歷史（至少 3 筆），否則表定
06  IF 車的 GPS 在 15 分鐘內 AND 算得出今天的延誤: base 平移，status <- live
07  ELSE IF 車今天有 GPS 但超過 15 分鐘: status <- stale
08  ELSE status <- historical 或 schedule_only
09  IF held: RETURN maybe_passed（附看到車的時間；還沒超過 base.high 時附可能回來的時間）
10  IF at > base.high:
11      RETURN passed（已超過表定結束 +45 分）或 maybe_passed（還沒超過）
12  RETURN status, base
```

**為什麼要有 `maybe_passed`：** 有些車會先路過，之後才繞回來收。早期版本在到點前 10 分鐘問，有 19.3% 會誤說「已經過了」，使用者就不出門了。「常繞回來的點」＝ 最近 8 週至少 4 筆到點，而且其中至少 25% 在到點前 10 分鐘以上還有另一次經過。推薦不會選 `maybe_passed` 的點。

### 6.6 LLM Agent

| 項目 | 設計 |
|---|---|
| 模型 | Claude Haiku 5.5（`claude-haiku-5-5`），官方 SDK 的 tool calling，不用 Agent 框架 |
| 工具 | `recommend_stops`（推薦，可填出發時間、最晚時間）、`nearby_stops`（附近的點、今天時段與 ETA、回收時段）、`day_schedule`（某一天幾點收，可查 2026-10-05 到今天 +7 天） |
| 流程上限 | 最多 3 輪工具呼叫；每次呼叫 Claude 逾時 15 秒 |
| 對話 | App 帶回最近 5 輪；後端不存。每一輪的數字都要重新查 |
| 回傳 | `reply`（中文回答）、`tool_results`（查詢依據，App 用來顯示站點連結；網頁版還有步行路線按鈕）、`at` |

**怎麼防止 LLM 亂講：**

1. 工具的輸入**沒有位置和現在時間**，由後端填入，Claude 編不出來。
2. 工具結果交給 Claude 前，先**拿掉座標**。
3. System prompt 規定時間、地址、距離只能用工具查到的；沒查到就說沒有資料。
4. 回答送出前，程式去掉 Markdown 符號，並把漏出來的簡體字換成繁體。
5. Claude 失敗、回答被截斷或是空的，就回 503，不給半句話。

第 3 點靠提示詞，**沒有程式逐一核對回答裡的數字**，也還沒有正式評估（§8.6）。

## 7. Domain Knowledge & RAG

清運領域知識直接寫進程式與設定，不是讓 LLM 憑印象回答：

| 領域知識 | 用在哪裡 |
|---|---|
| 週三、週日大多不收一般垃圾 | 依 84004 每站的時段判斷，不寫死 |
| 國定假日停止沿街收運，改定點 | `national_holidays`（2026 年名單）；ETA 回 `no_data`，推薦回停收訊息 |
| 表定時間不等於實際到點 | 用實測的 −9／+9 分當範圍 |
| 車會先路過、再繞回來收 | `maybe_passed` 與「常繞回來的點」 |
| 同一台車今天晚了，後面的點通常也會晚 | 今天遲到修正 |
| 一般垃圾與資源回收時段不同 | 時段分 `general`、`recycle`；推薦與 ETA 只算一般垃圾 |
| 深夜跨日的時段 | 到點時間以服務日期計算，平均不會算錯 |

**RAG：Planned，期末不做。** 目前需要的規則不多，寫進程式比較準、也測得到。以後要回答「這種東西算不算回收」這類問題，才需要檢索官方文件。RAG 的任務是檢索與引用規則，不取代 GIS 或 ETA。

## 8. Evaluation & Results

| Evaluation Target | Metrics | 比較對象 | 狀態 |
|---|---|---|---|
| ETA | MAE、RMSE、落在範圍內的比例、誤判已過 | 表定／歷史／完整方法 | Verified（離線） |
| 推薦 | 趕上率、回答率、等待時間 | 直線最近／3 種 ETA 的推薦 | Verified（離線） |
| GIS 與步行 | 步行時間誤差 | — | Planned |
| LLM Agent | 工具選擇、數字可追溯 | — | Planned（只有非正式測試） |

完整報告：[`docs/research/eta-evaluation.md`](docs/research/eta-evaluation.md)、[`docs/research/recommendation-evaluation.md`](docs/research/recommendation-evaluation.md)。

### 8.1 GPS 資料切分（2026-11-24 決定）

依時間切，不隨機切，避免時間洩漏（§6.3）。

| 段落 | 時間（臺北） | 用途 | 實際天數 |
|---|---|---|---|
| 開發段 | 2026-10-05 ～ 2026-11-06 | 設計方法、調參數 | 28 個收運日 |
| 測試段 | **2026-11-07 00:00 以後** | 只在最後打分數。**不能拿來調參數** | 8 個完整收運日（用到 2026-11-19 為止） |

- **為什麼切在 11-07：** 2026-11-06 23:32 起改成每 5 分鐘抓一次，之前是每 10 分鐘，測試段的到點時間判斷較準。
- 測試段 8 天是 11-07、11-09、11-10、11-12、11-13、11-14、11-16、11-17。
- 每次改規則後，測試段只跑一次，跑完不再調參數。ETA 因為改過規則，前後共評了幾版，每一版都記在評估報告。
- 2026-12-11 之後由 `worker` 新收的 GPS 還沒拿來評估，可當未來的新測試段。

### 8.2 實驗設定

| | ETA | 推薦 |
|---|---|---|
| 題目 | 測試段 115,742 筆偵測到的到點，各在到點前 10、30、60 分鐘問一次 | 5,000 題假使用者：在收運點旁 100～400 m，表定開始前 0～60 分發問 |
| 答案 | 從 GPS 偵測到的到點時間 | 推薦的點有沒有一筆到點，晚於「問題時間＋步行」 |
| 不偷看未來 | 今天的到點每題都用當時以前的 GPS 重新偵測 | 同左 |
| 步行 | — | 全部方法都用直線 × 1.3 ÷ 1.2 m/s |
| 信賴區間 | — | 以日期為單位重抽 1,000 次 |

### 8.3 結果：ETA 誤差

三種方法都答得出來的題目（加入 `maybe_passed` 之前的版本）：

| 提前 | 方法 | MAE（分） | RMSE（分） | 落在範圍內 |
|---|---|---|---|---|
| 10 分 | 表定 | 5.15 | 7.48 | 86.6% |
| | 歷史 | **5.01** | 7.49 | 70.0% |
| | 完整 | 5.29 | 7.70 | 66.9% |
| 30 分 | 表定 | 5.27 | 7.85 | 86.6% |
| | 歷史 | **5.13** | 7.73 | 69.2% |
| | 完整 | 6.42 | 9.37 | 62.1% |
| 60 分 | 表定 | 5.40 | 8.13 | 86.2% |
| | 歷史 | **5.27** | 8.03 | 68.9% |
| | 完整 | 6.58 | 9.91 | 62.4% |

- 平均誤差約 5～6.6 分鐘。歷史只比表定好一點點（0.13～0.14 分）。
- **完整方法（加今天遲到修正）沒有比較準，提前越久越差。** 這是如實記錄的負面結果。

### 8.4 結果：誤判「已經過了」

到點前 10 分鐘問，車其實還沒來：

| 方法 | 加入 `maybe_passed` 前：說已過 | 加入後：說已過 | 加入後：說可能已過 |
|---|---|---|---|
| 表定 | 16.9% | 15.5% | 1.4% |
| 歷史 | 16.6% | 6.7% | 9.9% |
| **完整** | **19.3%** | **6.7%** | 11.5% |

那 11.5% 是把錯的答案換成「不確定」，**不是答對**。車走了 10 分鐘後，還說「沒過」的不到 0.1%。

### 8.5 結果：推薦趕上率

| 方法 | 回答率 | 趕上率 | 95% 區間 |
|---|---|---|---|
| 直線最近 | 99.8% | 93.6% | 92.8～94.4% |
| 推薦＋表定 | 96.8% | 99.8% | 99.7～99.9% |
| 推薦＋歷史 | 97.4% | 99.8% | 99.7～99.9% |
| **推薦＋完整 ETA（正式版）** | 97.0% | **99.9%** | 99.8～99.9% |

正式版比直線最近多 **6.3 個百分點**（95% 區間 5.5～7.1）。讀這個數字要一起看：

- **分母不含不知道結果的。** 4,850 個主推薦中，1,079 個（22.2%）當天沒偵測到到點，不算進去。以全部 5,000 題當分母，確定趕上的是 75.3%；理想上限是 92.6%。
- **三種 ETA 看不出差別。** 它們共用「已經過了」的排除，又都用保守的 `eta_low`。這次評估分不出好處各來自哪一部分。
- **要等。** 等待中位數 54.6 分，P90 266.8 分（直線最近是 49.4 與 258.5 分）。
- **題目偏簡單。** 都在某一站快要收之前發問。

### 8.6 還沒評估的

LLM Agent 的正確率、真實步行路線與時間、真實使用者。LLM 只用真的 Claude 非正式問過數十題（§13.2），不能當成準確率。

## 9. Milestones

### Phase 0 — Research & Feasibility (Done)

- [x] 確認官方資料集可取得、欄位、更新頻率與授權。
- [x] 確認路線、車輛與收運點能否可靠對應（GPS 判斷到點，`stop_arrivals`）。
- [x] 決定 MVP 區域（最後做臺中全市）。
- [x] 蒐集文獻並建立 Article Summary Table（`docs/proposal/03a-related-work-ai.md` §4、`docs/proposal/proposal-integrated.md`）。
- [x] 透過 Superpowers Brainstorming 確認設計與技術選型。

### Phase 1 — Core Prototype (Done)

- [x] 收運點與 GIS 查詢。
- [x] 排程與歷史 ETA Baseline。
- [x] 步行時間與時間餘裕計算。
- [x] 候選點推薦與備案。
- [x] 地圖及文字介面（網頁版、Android App）。

### Phase 2 — Agent & Model Improvement (Done，RAG 與 ML 不做)

- [x] LLM 工具調用與可解釋結果。
- [ ] RAG（期末不做，§7）。
- [x] 改善 ETA（今天遲到修正、`maybe_passed`；機器學習列為未來工作）。
- [x] 增加異常與資料過期處理。

### Phase 3 — Evaluation & Delivery (In Progress)

- [x] Baseline 與改良方法比較（ETA 3 種方法、推薦 4 種方法）。
- [x] 論文（`docs/final/paper/`）、簡報（`docs/final/slides/`）、影片（<https://youtu.be/27KS925MKRM>）。
- [x] README、DESIGN 更新成期末版；線上版上線。
- [x] 解析報告與資訊圖表（`docs/final/dic3/`）。
- [x] AI 對話紀錄（`docs/final/ai-logs/`，收錄部分組員的對話）。

## 10. Technology Decisions

> P1 選型細節、比較與來源見 [`docs/architecture/p1-tech-selection.md`](docs/architecture/p1-tech-selection.md)（2026-11-22 決定）。

| Decision | Current State | Selection Criteria |
|---|---|---|
| Application architecture | Decided: Modular Monolith | 模組邊界、測試性、部署與未來拆分成本 |
| Backend framework | Decided: Python + FastAPI | 熟悉度、API 開發效率、ML 整合、部署 |
| Android client | Decided: Jetpack Compose + MVI（2026-12-16 由 MVVM 改） | App 只呼叫後端 API，API Key 留在後端 |
| Web client | Decided: React + TypeScript + Vite + MapLibre GL JS（`web/`，2026-12-17） | 和 Android 共用後端 API；同網域代理，後端不用開 CORS |
| Map rendering | Decided: MapLibre + 國土測繪中心「臺灣通用電子地圖」 | zoom 16 以上與 App 使用授權待向國土測繪中心確認 |
| Database / Spatial DB | Decided: PostgreSQL + PostGIS（Docker Compose） | 空間查詢、資料規模、部署成本 |
| Geocoding | Decided: 臺中市 GIS 門牌本地比對為主，TGOS 備援 | 97.0% 有座標（座標未逐點人工核對），見 `docs/research/geocoding-local-match-trial.md` |
| ETA modeling stack | Decided: 統計方法（表定／歷史／今天遲到修正），不用 ML（2026-12-15 確認期末不做 ML） | 資料品質、Baseline 成效、可解釋性 |
| Walking route provider | Decided: Valhalla pedestrian（OSM 路網，FOSSGIS 公開伺服器；備案自架） | 台中涵蓋率、步行路網、費用與配額 |
| LLM provider / orchestration | Decided: Claude API（Haiku 5.5），官方 SDK tool calling，不用 Agent 框架 | Tool Calling、成本、測試能力 |
| RAG / vector store | Decided: 期末不做（§7） | 是否確有檢索需求、資料量、維護成本 |
| Deployment | Decided: GCP 單台 VM + Docker Compose + Cloudflare Tunnel（2026-12-16） | Demo 需求、成本、API 金鑰安全 |

**Decision Rule:** 重大技術選型先進行 Brainstorming，確認後再更新本表及對應 Specification；遵循 KISS / YAGNI，避免過早引入大型依賴。

## 11. Risks, Limitations & Future Work

### 11.1 Risks & Answers

Proposal 階段列的問題，現在的答案：

1. **Data Availability：** 可用。29 天收集覆蓋率 98.3%，API 只有 1 次回空資料。官方不給歷史，要自己收；主機關機那段補不回來。
2. **Update Latency：** 夠用但不精細。約每 5 分鐘更新，用內插補中間；單次快照約 18% 的車超過 30 分鐘沒更新，所以要標 `stale`。
3. **Entity Matching：** 用車牌對應，涵蓋 96.1% 的收運點。
4. **Ground Truth：** 沒有官方到點紀錄，改用 GPS 偵測（§6.4）。這也是評估最大的限制。
5. **Walking Accuracy：** 用 Valhalla 步行路網；準確度還沒評估。
6. **Cold Start：** 沒有歷史的點退回表定時間，標 `schedule_only`。
7. **Fallback：** 見 §3.5；證據不夠時回 `maybe_passed` 或「沒有確定趕得上的點」。
8. **Privacy：** 後端不存位置、log 不記座標、座標不給 Claude（§2.4）。
9. **Research Gap：** 在我們看過的文獻與服務裡，沒有把垃圾車 ETA 和居民步行時間合在一起判斷的（`docs/proposal/03c-research-gap.md`）。
10. **MVP Feasibility：** 直接做全市 29 區，不用挑區。
11. **84004 表定資料過時（2026-11-24 記錄）：** 84004 是「不定期更新」，我們只匯入一個固定版本（v1，2026-11-16 下載，sha256 見 `docs/research/geocoding-local-match-trial.md` §8），**沒有自動檢查新版本**。臺中市改了路線或時段，App 會顯示舊的時段，ETA 退回表定時間時也會跟著錯。
    - **現況：** 2026-12-08 和官方班表 PDF 核對，96.2% 的時段一致；中區、和平區差最多（`docs/research/opendata-api-check.md` §10.2）。
    - **減輕：** ETA 優先用即時 GPS 和歷史到達時間，表定時間是最後才用的。
    - **Demo 前手動檢查：** 重新下載 84004，比對 sha256 和 v1 是否相同（PowerShell：`Get-FileHash <檔案> -Algorithm SHA256`）。不同就是新版本，要決定換不換（換版本要整批重建，見 `docs/plans/2026-11-22-team-setup-checklist.md` §2.4）。
    - **未實作的可能做法：** 某些點的實際到達時間長期偏離表定時段，可能代表路線改了，可以用 `stop_arrivals` 找出來。

### 11.2 Limitations

| 限制 | 影響 |
|---|---|
| 答案是 GPS 偵測的，不是人工記錄 | 所有誤差與趕上率都是「和偵測結果比」，偵測本身的誤差沒算進去 |
| 測試段只有 8 天、只有臺中 | 不能推論到其他季節或城市 |
| 約 35% 的（點、日期）沒偵測到到點（開發段最後兩週） | 這些情況沒有答案，真實趕上率可能較低 |
| 今天遲到修正沒有讓 ETA 更準 | 正式版仍使用它；趕上率看不出好壞 |
| 推薦不考慮等待時間 | 可能推薦走 2 分鐘、但要等 1 小時的點 |
| 提前 10 分鐘問，仍有 6.7% 誤說「已經過了」 | 使用者可能因此沒出門 |
| LLM、步行路線、真實使用者沒有正式評估 | 不能宣稱這些部分的準確度 |
| 只算步行；推薦與 ETA 只算一般垃圾 | 騎車、開車、資源回收只能自己判斷 |
| 611 個點沒有座標、81 個可疑 | 這些點不會出現在搜尋與推薦 |
| 國定假日名單只有 2026 年 | **2027-01-01 起要手動補**，不然假日會照平常推薦（`backend/app/core/config.py`） |
| API 沒有登入驗證；正式資料庫沒有排程備份 | 網址公開，任何人都能呼叫；VM 磁碟壞掉資料就沒了 |
| Android App 沒在實體手機測過 | 只在模擬器走過 |

### 11.3 Future Work

1. **機器學習 ETA：** 分位數迴歸、分辨「路過」與「真的在收」，用 2026-12-11 之後新收的 GPS 當新測試段。
2. **推薦排序加入等待時間。**
3. **正式評估** LLM Agent 與步行路線，並做真實使用者測試。
4. **自動檢查 84004 新版本與國定假日名單。**
5. **維運：** 資料庫備份、API 驗證。
6. **RAG：** 有「怎麼分類、怎麼丟」這類需求時再做。

## 12. Implementation Mapping & How to Run

### 12.1 Implementation Mapping

| 設計 | 程式 | 測試 | 規格 |
|---|---|---|---|
| 收運點、座標匯入（§4.1） | `backend/app/modules/ingestion/stops.py`、`tgos.py`；`scripts/geocode/` | `backend/tests/ingestion/` | `docs/research/geocoding-local-match-trial.md` |
| GPS 匯入與即時收集（§4.2） | `backend/app/modules/ingestion/gps.py`、`worker.py` | `backend/tests/ingestion/` | `docs/specs/2026-12-11-gps-worker-design.md` |
| 資料表（§4.3） | `backend/app/db/models.py`、`db/migrations/` | `backend/tests/db/` | `docs/architecture/backend-architecture.md` §5 |
| 附近收運點、步行（§3.1） | `backend/app/modules/gis/service.py`、`valhalla.py` | `backend/tests/gis/` | `docs/architecture/backend-architecture.md` §4 |
| 到點偵測（§6.4） | `backend/app/modules/eta/arrivals.py` | `backend/tests/eta/` | `docs/specs/2026-12-08-eta-passed-window-design.md` |
| 三層 ETA 與狀態（§6.1、§6.5） | `backend/app/modules/eta/baseline.py`、`service.py` | `backend/tests/eta/` | `docs/specs/2026-12-07-eta-design.md`、`2026-12-08-eta-maybe-passed-design.md` |
| 推薦（§5） | `backend/app/modules/recommendation/service.py` | `backend/tests/recommendation/` | `docs/specs/2026-12-08-recommendation-design.md` |
| LLM Agent（§6.6） | `backend/app/modules/agent/service.py`、`tools.py` | `backend/tests/agent/` | `docs/specs/2026-12-08-chat-design.md` 及 12-17、12-18 的 chat 規格 |
| 評估（§8） | `backend/app/modules/eta/evaluate.py`、`charts.py`；`recommendation/evaluate.py` | `backend/tests/eta/`、`backend/tests/recommendation/` | `docs/specs/2026-12-15-recommendation-catch-rate-design.md` |
| API（§3.3） | `backend/app/api/` | `backend/tests/api/` | `docs/architecture/api-reference.md` |
| 所有門檻與參數 | `backend/app/core/config.py` | `backend/tests/core/` | 各數字旁的註解有寫來源 |
| 網頁版 | `web/src/` | `web/src/**/*.test.ts(x)` | `docs/specs/2026-12-17-web-app-design.md` |
| Android App | `android/app/src/main/` | `./gradlew testDebugUnitTest` | `docs/specs/2026-12-16-android-app-design.md` |
| 部署（§3.4） | `docker-compose.yml`、`scripts/deploy/` | — | `docs/architecture/deploy-gcp.md` |

### 12.2 How to Run

需要 Git 與 Docker Desktop。在 repo 根目錄（PowerShell）：

```powershell
copy .env.example .env                       # 填資料庫帳號密碼；要用 AI 問答再填 ANTHROPIC_API_KEY
docker compose up -d --build                 # 資料庫、後端、GPS worker
curl.exe http://127.0.0.1:8000/health        # 看到 "status":"ok" 就成功
docker compose --profile web up -d --build web   # 網頁版：http://127.0.0.1:8088
```

剛裝好時資料庫**沒有收運點**，要還原開發資料才查得到。開發資料檔不在 repo（放組內 Google Drive），還原步驟與常見問題見 [`docs/docker-guide.md`](docs/docker-guide.md) §4。沒有這個檔時，可從 OpenData 84004 重新匯入，步驟見 [`docs/research/geocoding-local-match-trial.md`](docs/research/geocoding-local-match-trial.md)。

### 12.3 How to Verify

| 要驗證什麼 | 指令 |
|---|---|
| 後端測試 | 建好虛擬環境（`docs/docker-guide.md`）、資料庫開著，在 `backend/` 跑 `pytest -q` |
| 網頁測試 | 在 `web/` 跑 `npm ci`、`npm test` |
| Android 測試 | 在 `android/` 跑 `./gradlew testDebugUnitTest` |
| 重算到點 | 在 `backend/` 跑 `python -m app.modules.eta.arrivals --from 2026-10-05 --to 2026-11-19` |
| 重跑 ETA 評估 | 在 `backend/` 跑 `python -m app.modules.eta.evaluate --workers 8 --out <檔案>` |
| 重跑推薦評估 | 在 `backend/` 跑 `python -m app.modules.recommendation.evaluate --from 2026-11-07 --to 2026-11-19 --workers 8 --out <檔案>` |

重算到點和重跑評估需要**歷史 GPS**。它太大，不在 repo，也不在開發資料檔裡，要向組員要。

### 12.4 Development Workflow

開發規則以 [`AGENTS.md`](AGENTS.md) 為準：確認設計 → 寫 `docs/specs/` → 寫 `docs/plans/` → TDD 實作 → 驗證 → 更新本文件。

| 位置 | 內容 |
|---|---|
| `README.md` | 專案介紹、安裝、執行與 Demo |
| `docs/specs/`、`docs/plans/` | 各功能的規格與開發計畫 |
| `docs/architecture/` | 後端架構、API、選型、部署 |
| `docs/research/` | 資料實測與評估報告 |
| `docs/proposal/`、`docs/final/` | 期中提案；期末論文、簡報、影片腳本、解析報告、AI 對話紀錄 |

## 13. Implementation Status

### 13.1 Summary

| Area | Status | 一句話 |
|---|---|---|
| Data Acquisition | Verified | 收運點、歷史 GPS 已匯入；`worker` 每 5 分鐘收即時 GPS |
| GIS Engine | Implemented / Verified（部分） | 附近收運點、步行時間與路線；步行準確度沒評估 |
| ETA Engine | Implemented / Verified | 測試段離線評估完成（§8.3、§8.4） |
| Recommendation Engine | Implemented / Verified（部分） | 測試段離線評估完成（§8.5）；評估用直線步行 |
| LLM Agent | Implemented / Verified（部分） | 單元測試用 Mock Claude；真的 Claude 只有非正式測試 |
| Web UI | Implemented / Verified（部分） | 已上線；2026-12-22 在線上版走過推薦、附近、步行、問答 |
| Android App | Implemented / Unverified | 模擬器走過，沒在實體手機測 |
| Deployment | Implemented / Verified（部分） | GCP VM 對外正常；沒有排程備份 |
| RAG | Planned | 期末不做 |

測試數（最後一次實跑）：後端 398、網頁 93、Android 81，全部通過。外部服務（Claude、Valhalla、GPS API）在這些測試裡都是假的。

### 13.2 Verification Log

各項的詳細驗證紀錄，依時間累加；較早的敘述是當時的狀況。

| Area | Status | Notes |
|---|---|---|
| Requirements | Implemented | FR-01～FR-10 都有實作，驗證程度見 §2.3 |
| Architecture | Implemented | 模組化單體（FastAPI + PostGIS），Docker Compose；部署見下方 Deploy 列 |
| Data Sources | Verified | 84004 收運點／時段、83558 GPS（歷史＋即時），見下方 Data Ingestion 各列 |
| Backend API Skeleton | Verified | FastAPI + Docker Compose + `/health`；7 支 API 的規格在 `backend/app/api/schemas.py`。2026-11-24 先回固定假資料（pytest 與 Docker 實測）；2026-12-08 起全部換成真資料，網頁版與 Android App 都已接上 |
| Database Schema | Verified | 4 張表 + Alembic `0001`，`api` 啟動時自動 migrate（2026-11-24 pytest 與 Docker 實測）。`0002` 加 `stop_arrivals.evidence_at`（2026-12-07 pytest 與本機 DB 實測；2026-12-08 改成有舊資料也能升級）。`0003` 加 `stop_arrivals (service_date, car)` 索引（2026-12-08 pytest 與本機 DB 實測）。`0004` 加 `stop_arrivals.early_pass_at`（2026-12-10 本機重新回補 345,064 筆實跑） |
| Data Ingestion：84004 + 座標 | Verified | 20,090 點、19,216 有座標、81 筆 `suspect`（2026-11-24 實跑，見 `docs/research/geocoding-local-match-trial.md` §8）。2026-11-26 起用 TGOS 補 263 點，共 19,479 點有座標、611 點沒有（同檔 §9）。座標本身仍未人工核對 |
| Data Ingestion：歷史 GPS | Verified | 1,710,839 筆，2026-10-05～2026-11-19（2026-11-24 實跑，見 `docs/research/opendata-api-check.md` §3）。即時收集 worker：Verified（2026-12-11），見下一列 |
| Data Ingestion：即時 GPS worker | Verified | `backend/app/modules/ingestion/worker.py`＋compose `worker` 服務：每 5 分鐘（:02、:07…）抓 83558 → 寫 `vehicle_observations`（`source='api'`）→ 重算今天的 `stop_arrivals`，同一個交易。2026-12-11 實跑：13:04～13:37 共 8 輪，每輪新增 228～621 筆、`max(observed_at)` 持續前進，今天到點 34 → 241 筆，`/health` 落後約 3 分，ETA 回 `passed`；停 api／停 worker 互不影響，Docker 重開後自動恢復。實跑時發現兩個問題，都已修正並補單元測試：13:07、13:12 這兩輪重複抓了一次（等待提早醒來，ef679a6）；一筆怪資料（速度 `inf`、NUL 字元）會讓整輪寫入失敗（8787ee8）。修正後 13:56～14:07 又實跑 4 輪，沒有重複，每輪新增 291～312 筆，今天到點增加到 511 筆。電腦或 Docker 關著的時段收不到、也補不回來（12:05～13:04 就是這樣）。舊收集程式尚未停（`docs/specs/2026-12-11-gps-worker-design.md`） |
| `d1`～`d7` 星期對應 | Verified | = 星期一～日。GPS 驗證（`opendata-api-check.md` §10.1）＋環保局各區班表 PDF 交叉核對（§10.2，2026-12-08）：194/197 筆星期標籤一致、和平區週三點只排 `d3`。`d7` 兩邊都沒有時段 |
| Deploy Host + Tunnel | Implemented / Unverified | `docker-compose.yml` 的 `tunnel` 服務（Quick Tunnel，`--profile tunnel`）。2026-11-25 在試用主機測通 `https` `/health`（電腦端＋手機行動網路）；重開機測試與備份要等正式部署主機（試用主機設定不能改）。操作見 `docs/architecture/deploy-host.md` |
| Deploy：GCP VM | Implemented / Verified（部分） | 單台 Compute Engine VM（`e2-small`、`asia-east1-b`）跑同一份 `docker-compose.yml`，開機腳本 `scripts/deploy/gcp-startup.sh`。2026-12-16 實測：VM 內 `/health`、`/routes/walk` 正常，`worker` 每輪抓到 662 筆 GPS，VM 重開機後 49 秒內 `/health` 自己恢復；沒有開入站的埠，SSH 只走 IAP。對外 `https` 網址：新增 `tunnel-named` 服務（Cloudflare 帳號 tunnel，`TUNNEL_TOKEN`），2026-12-16 放上真的 token，從一台電腦測通 `/health`，VM 重開機後約 34 秒自己恢復；手機行動網路還沒測。還原開發資料、備份、`ANTHROPIC_API_KEY` 還是 Planned（`docs/architecture/deploy-gcp.md`）。**2026-12-20 從外部打公開網址 `https://garbagego.anjyue.com`**：`/api/health` 正常（GPS 是當天的）、附近收運點回 50 點、推薦（2 秒，主推薦＋2 備案）、ETA（`live`）、步行路線（`valhalla`）、AI 問答（5 秒，真的 Claude）都正常，所以正式環境已經有收運點資料和 API Key；還原方式由管主機的人處理，本文件沒記錄。備份仍 Planned |
| GIS Engine | Implemented / Verified（部分） | `GET /stops/nearby` 換成真資料（`backend/app/modules/gis/service.py`）：PostGIS 直線距離、最多 50 點、不回 `suspect`、TGOS 座標當 `approx_nearby_number`、國定假日不標時段（2026-12-07 pytest 與本機 2 萬點實測）。`GET /stops/{id}` 也換成真資料：沒座標或 `suspect` 回 404、沒車牌回 `""`（2026-12-07 pytest 與本機實測）。`GET /routes/walk` 接 Valhalla，失敗或超過 5 秒改直線粗估 `fallback`（2026-12-07 pytest 與真 Valhalla 實測）。多點步行時間 `walk_times`：Valhalla `/sources_to_targets` 一次算多點，整批失敗或單點走不到改直線粗估（2026-12-08 pytest 與真 Valhalla 實測） |
| ETA Engine | Implemented / Verified | `backend/app/modules/eta/`：GPS 內插判斷到點（只算表定 −30／+45 分內的經過；本機回補 345,064 筆）、表定／歷史平均／今天遲到修正、狀態判斷；`GET /stops/{id}/eta` 換成真資料（2026-12-07 pytest 與本機實測）。2026-12-08 改到點規則後的測試段評分：表定與歷史 MAE 約 5.0～5.4 分，遲到修正最差；到點前 10 分鐘問的「誤判已過」22.5% → 16.9%（表定；遲到修正 19.3%）。**2026-12-10 新增 `maybe_passed`（可能已過）**：常繞回來的點車提早經過、或沒看到車但已超過 `eta_high` 時，先回 `maybe_passed`，到表定結束 +45 分才回 `passed`；推薦不選它（`stop_arrivals.early_pass_at`、migration 0004；單元測試＋離線評分，Implemented / Verified）。測試段只跑一次、沒調參：提前 10 分的硬「誤判已過」遲到修正 19.3% → 6.7%、表定 16.9% → 15.5%；另有 11.5%（遲到修正）／1.4%（表定）回 `maybe_passed`，那是「不確定」，不算答對。到點後 10 分「說沒過」仍是 0.0%。開發段後 2 週已用來挑參數；沒偵測到到點的（點、日期）測不到規則 B 的代價。App 已處理這個新值（2026-12-16，`android/`）。見 `docs/research/eta-evaluation.md` §10。即時 GPS 由 worker 每 5 分鐘更新（2026-12-11 起） |
| Recommendation Engine | Implemented / Verified（部分） | `POST /recommendations` 換成真資料（`backend/app/modules/recommendation/service.py`）：附近點 → ETA → Valhalla 一次算最近 10 點的步行（失敗改直線）→ slack = `eta_low` − 步行 − 3 分 → 可行的點依步行短、資料新排序，1 個主推薦 + 最多 2 個備案；全部不可行回 `message`（2026-12-08 pytest 171 passed；本機開發 DB + 公用 Valhalla 手動打一次，1.74 秒）。趕上率離線評估（2026-12-15，測試段只跑一次、沒調參）：`full` 99.9%、直線最近 93.6%，差 6.3 個百分點（95% 區間 5.5～7.1）；只算有偵測到點的主推薦（約 22% 沒有）；等待中位數約 55 分、P90 約 4.5 小時（`docs/research/recommendation-evaluation.md`） |
| LLM Agent | Implemented / Verified（部分） | `POST /chat`：Claude Haiku 5.5，現在有 3 個工具，最多 3 輪。2026-12-08 第一版只有 `recommend_stops`、`nearby_stops`，Mock 測試通過。2026-12-16 第一次用真的 Key 在正式後端問 1 題，3.2 秒回答、沒有編造站點；當時正式後端沒有收運點，有資料時的回答還沒測過（`docs/specs/2026-12-08-chat-design.md`）。**2026-12-17 新增第 3 個工具 `day_schedule`**：查 2026-10-05 到今天 +7 天任一天附近點幾點到，每站標 `actual`（GPS 紀錄）／`estimated`（推測，過去沒紀錄或未來）／`seen`（常繞回來的站提早路過、之後沒有 GPS，不確定是不是收運那次）／`none`（今天還沒有紀錄；今天只回報已發生的事，並附 GPS 最新時間）；pytest 351 passed，同樣只有 Mock Claude，真的 Claude 會不會選對工具、算對日期還沒驗證（`docs/specs/2026-12-17-chat-day-schedule-design.md`）。**2026-12-18**：`recommend_stops` 加 `depart`（今天幾點才出發，從那時開始算來不來得及）；使用者只說一個時間、沒說是出發還是倒完時，Claude 先反問；問別的地方（例如逢甲）時說只能查現在位置附近；不答應工具做不到的事、不問「要不要我…」；推薦要講「以走路計算」（沒有交通工具選項）；用 depart 查不到時 message 會給最晚出發時間，Claude 不自己編；pytest 379 passed；2026-12-18 用真的 Claude（Haiku 5.5）打過 10 題範例問題，工具選擇正確，反問本身還沒用真的 Claude 測（`docs/specs/2026-12-18-chat-depart-time-design.md`）。**2026-12-18 加對話紀錄**：`/chat` 多選填 `history`（最近 5 輪問答，後端不存），Claude 照前面的對話理解「那 19:30 呢」「出發」，但數字一律重查；pytest 387 passed（Mock Claude）（`docs/specs/2026-12-18-chat-history-design.md`）。2026-12-19：prompt 要求只用純文字、不用 Markdown（網頁把 `**粗體**`、表格符號原樣顯示）；pytest 388 passed（Mock Claude）。同日：`nearby_stops` 說明與 prompt 寫明今天的資源回收表定時段（`kind = recycle`）可以查，修正 Claude 先說查不到、下一輪又改口；pytest 391 passed（Mock Claude），真的 Claude 問一次有直接用 `nearby_stops` 回答。同日：prompt 要 Claude 先講 `primary`（App 標題和按鈕指向它），後端回傳前刪掉 `**`、反引號、`#` 標題符號，prompt 要求每一句都用繁體中文；pytest 394 passed（Mock Claude），真的 Claude 30 題：主推薦先講、無 Markdown 符號，修好後的 10 題沒有簡體字。同日：prompt 要 Claude 不在回答裡提「工具」、沒有趕得上的車時不給「早點出門」「改去別處」這類空泛建議；pytest 396 passed（Mock Claude），真的 Claude 8 題針對性測試全過、31 題回歸 30 過（沒過的 1 題是追問本身有歧義，Claude 反問是對的）。2026-12-22：回答裡漏出來的簡體字由程式換成繁體，只換簡體專用字，避免把地名「中興里」改錯；pytest 398 passed（Mock Claude），還沒在線上版用真的 Claude 確認 |
| RAG | Planned | 期末不做，理由見 §7 |
| UI / Map | Implemented / Unverified | Android App（`android/`）：Figma 21 個畫面，接 7 支 API。2026-12-16：81 個單元測試通過（假 API／MockWebServer）、lint 0 錯誤；用假後端在 Android 14 和 Android 8 模擬器走過主要流程，Android 14 上逐一看過 7 種 ETA 狀態、不認得的值和錯誤畫面。線上 API 實測 `/health`、空清單、沒有推薦、`/chat` 503；線上沒有收運點資料，有推薦結果的流程和步行路線改用本機後端＋真資料（2026-11-17）驗證；設定 Key 後在 App 看過 1 題真的 AI 回答（當時查無站點）；還沒在實體手機測過（`docs/specs/2026-12-16-android-app-design.md`） |
| Web UI | Implemented / Verified（部分） | `web/`：Figma 畫面的網頁版，手機寬度照設計稿，960px 以上改成左側導覽列＋內容＋固定地圖。2026-12-17：65 個單元與畫面測試通過（假 API）；無頭 Chrome 用本機後端＋真資料走過主要流程，用假資料看過全部 ETA 狀態與錯誤畫面。容器已部署到 GCP VM，經 Cloudflare 的公開網址測通；正式資料庫沒有收運點，有資料的流程還沒在正式環境測過（`docs/specs/2026-12-17-web-app-design.md`）。2026-12-18：問答頁改成對話紀錄，一輪一輪往下排，送最近 5 輪給 `/chat`，回到問答首頁就清掉；72 個測試通過（假 API）（`docs/specs/2026-12-18-chat-history-design.md`）。2026-12-19：回答頁底部改成真的輸入框，直接在同一頁接著問；修好新版 Chrome 按「再問一個」整頁空白；74 個測試通過（假 API），本機 Chrome 用真的 Claude 走過接著問。2026-12-19：出發位置存在分頁的 sessionStorage，重新整理還在、關掉分頁就清掉（使用者確認，AGENTS.md §9.4）；沒位置點「問清運」先去選位置，選好回問清運；91 個測試通過（假 API）。2026-12-19：AI 回答有推薦站點時，回答頁直接放「查看步行路線」；93 個測試通過（假 API）。2026-12-20：公開網址的後端 API 從外部實測都正常（見 Deploy：GCP VM 列）；當時還沒用瀏覽器走過正式環境的畫面。2026-12-22：用瀏覽器在線上版走過推薦、附近收運點、步行路線、AI 問答，README 截圖與 Demo 影片都是線上版 |
| Evaluation | Implemented / Verified（ETA、推薦） | ETA：測試段 115,742 筆偵測到點 × 提前 10／30／60 分（另問到點後 10／30 分算「漏報已過」）× 3 種方法；每題只用問題時間以前的 GPS 重新判斷今天的到點（2026-12-08 改到點規則後重跑，附誤差分布與提前時間曲線圖，`docs/research/eta-evaluation.md`）。2026-12-10 加 `maybe_passed` 後重評：硬誤判已過和可能已過分開算；開發段改版前後各跑一次（驗收三項通過），測試段只跑一次、沒調參（`eta-evaluation.md` §10）。答案是偵測出來的，不是人工記錄。推薦：測試段 5,000 題假使用者（收運點旁 100～400 m、表定前 0～60 分發問）× 4 種方法（直線最近／表定／歷史／完整 ETA），以偵測到點判斷趕不趕得上，95% 區間以日期為單位重抽（`backend/app/modules/recommendation/evaluate.py`、`docs/research/recommendation-evaluation.md`）。GIS、Agent 評估仍是 Planned |

### E2E 報告保存（Verified）與 Pages 部署（Implemented / Unverified）

測試 job 產生可展開的 Actions 摘要與 14 天離線 Artifact。發布 job 另將 HTML 和失敗截圖保存至 `gh-pages` 的 `e2e/<run_id>/<run_attempt>/`，使用 GitHub Actions 部署 Pages，確認線上內容與原始 HTML 一致後提供當次連結。Pages 需管理員啟用。歷史報告與截圖可能公開，分支保存期限不受 Artifact 到期日限制。詳見 [操作說明](e2e/README.md)。

## 14. Change Log

| Version | Date | Changes |
|---|---|---|
| v0.1 | 2026-10-20 | 建立初始設計草案；定義研究目標、邏輯架構、資料需求、候選演算法、評估方向與待決策事項 |
| v0.2 | 2026-11-22 | 完成 P1 技術選型（§10）：Android（Compose + MVVM）、MapLibre + 臺灣通用電子地圖、Valhalla 步行、臺中門牌本地 Geocoding + TGOS 備援、Claude API、FastAPI + PostGIS |
| v0.3 | 2026-11-24 | 第 1 週 Task 3～6 完成：資料表、84004 與座標匯入、歷史 GPS 匯入、`d1`～`d7` = 星期一～日（§13） |
| v0.4 | 2026-11-24 | 新增 GPS 資料切分規則（§8.1）：2026-11-07 以後只當測試段 |
| v0.5 | 2026-11-24 | ETA 估計順序改成「即時 GPS → 歷史到達時間 → 表定時間」；API 新增 `status = historical`、`risks` 新增 `historical_only`（`docs/architecture/backend-architecture.md` §4） |
| v0.6 | 2026-12-07 | `GET /stops/nearby` 換成真資料；架構師決定：`suspect` 點不回傳、TGOS 座標當 `approx_nearby_number`、一次最多 50 點（`docs/architecture/api-reference.md` §2.2、§4） |
| v0.7 | 2026-12-07 | `GET /stops/{id}` 換成真資料；架構師決定：沒座標的點回 404、沒車牌回空字串（`api-reference.md` §2.3、§4） |
| v0.8 | 2026-12-07 | `GET /routes/walk` 換成真資料（Valhalla，失敗改直線粗估）；Valhalla 路線精度 6 實測確認（`api-reference.md` §2.6） |
| v0.9 | 2026-12-07 | ETA v1：GPS 判斷到點、表定／歷史／今天遲到修正（取代 Distance-Speed）、`passed` 改成「有到點紀錄或超過 `eta_high`」；`GET /stops/{id}/eta` 換成真資料；測試段評分完成（`docs/specs/2026-12-07-eta-design.md`、`docs/research/eta-arrivals.md`、`docs/research/eta-evaluation.md`） |
| v0.10 | 2026-12-08 | ETA 評分修正：今天的到點改成每題用問題時間以前的 GPS 重新判斷（初版低估「誤判已過」：3.9% → 22.5%），初版數字作廢；評分可多程序平行跑並輸出曲線圖（`docs/research/eta-evaluation.md`） |
| v0.11 | 2026-12-08 | `POST /recommendations` 換成真資料；新增 `gis.walk_times`（Valhalla `/sources_to_targets`，一次算多點）（`docs/specs/2026-12-08-recommendation-design.md`） |
| v0.12 | 2026-12-08 | `POST /chat` 換成真的：Claude 用工具查推薦和附近收運點後回答；工具結果送給 Claude 前拿掉座標；每分鐘 10 次限制、失敗回 503（`docs/specs/2026-12-08-chat-design.md`）。全部 API 都已換成真資料 |
| v0.13 | 2026-12-08 | ETA 到點規則：只算表定開始 −30 分～結束 +45 分內的經過，選時間上最接近表定的那次；表定偏差用開發段重算為 −9／+9 分；評分加「漏報已過」。提前 10 分的誤判已過 22.5% → 16.9%（`docs/specs/2026-12-08-eta-passed-window-design.md`、`docs/research/eta-evaluation.md`） |
| v0.14 | 2026-12-10 | ETA 新增 status `maybe_passed`（可能已過）和欄位 `seen_at`：證據不夠時不硬說 `passed`；推薦排除；`stop_arrivals` 加 `early_pass_at`（migration 0004）。測試段（只跑一次）`full` 提前 10 分硬誤判已過 19.3% → 6.7%，另 11.5% 回可能已過（`docs/specs/2026-12-08-eta-maybe-passed-design.md`、`docs/research/eta-evaluation.md` §10） |
| v0.15 | 2026-12-11 | 新增即時 GPS 收集 `worker` 服務：每 5 分鐘抓 83558、寫入 GPS、重算今天的到點（`docs/specs/2026-12-11-gps-worker-design.md`） |
| v0.16 | 2026-12-15 | 推薦趕上率離線評估：`recommend()` 可注入 ETA 設定和步行函式；測試段（只跑一次）`full` 趕上率 99.9%、直線最近 93.6%（`docs/specs/2026-12-15-recommendation-catch-rate-design.md`、`docs/research/recommendation-evaluation.md`） |
| v0.17 | 2026-12-16 | 新增 GCP 部署：單台 VM 跑 Docker Compose，`db`、`api`、`worker` 與重開機自動恢復已實測；`docker-compose.yml` 新增 `tunnel-named`（Cloudflare 帳號 tunnel），對外網址已開並從一台電腦測通（`docs/architecture/deploy-gcp.md`、`scripts/deploy/gcp-startup.sh`） |
| v0.18 | 2026-12-16 | 新增 Android App（`android/`）；前端架構由 MVVM 改成 MVI（`docs/specs/2026-12-16-android-app-design.md`） |
| v0.19 | 2026-12-17 | 新增網頁版（`web/`，React + Vite）與 `web` 容器（Caddy：靜態檔＋`/api` 代理）；改變 D3「不做網頁」的決定（`docs/specs/2026-12-17-web-app-design.md`） |
| v0.20 | 2026-12-18 | `/chat` 加選填 `history`，網頁問答可以接著問；改變原本「不記得前面的對話」的決定，後端仍不存對話（`docs/specs/2026-12-18-chat-history-design.md`） |
| v0.21 | 2026-12-20 | 狀態同步：§2.3 需求、§3.1 模組、§9 階段、§13 改成實際狀態；記錄公開網址 `https://garbagego.anjyue.com` 的外部實測；README 加 Demo 與評估結果 |
| v1.0 | 2026-12-22 | 期末版：§1～§12 由 Proposal 草案改寫成實際系統。新增 API、降級、資料表、到點偵測、ETA 狀態、LLM Agent 設計；§5 Pseudocode 改成和程式一致；§8 填入評估結果；§11 逐條回答風險並新增限制與未來工作；§12 改成程式對照、執行與驗證方式；§13 分成摘要與驗證紀錄。有座標的收運點數更正為 19,479 |
