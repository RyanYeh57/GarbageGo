# GarbageGo

臺中市垃圾清運收運點查詢與到點可行性推薦系統。

GarbageGo 是一個結合 Domain AI Agent、GIS、垃圾車資料與 ETA Prediction 的垃圾清運推薦系統。系統的目標不是只找最近的收運點，而是判斷使用者現在出發後，是否還有機會趕上垃圾車。

> **Status:** 期末版：系統已上線
>
> 線上版：**<https://garbagego.anjyue.com>**（網頁版，截圖與玩法見 [Demo](#demo)）。後端 7 支 API 都接上真資料，AI 問答用 Claude。各模組的驗證程度見 [Current Status](#current-status)。

## Problem

使用者只知道最近的收運點，不代表現在走過去還來得及。垃圾車的預定時間也不一定等於實際抵達時間，GPS 資料還可能延遲、缺失或不夠精確。

GarbageGo 要回答的核心問題是：

> **使用者現在應該前往哪一個收運點，才最可能趕上垃圾車？**

## Proposed Solution

GarbageGo 將整合下列資料與分析能力：

- 使用者位置與自然語言查詢
- 附近收運點與清運時段
- 垃圾車動態資料
- 歷史 JSON 資料
- GIS 距離與步行時間分析
- 垃圾車 ETA 估計
- 候選收運點可行性評估
- 推薦理由、風險與備選方案

LLM Agent 負責理解使用者需求、協調工具與說明結果；GIS、ETA 與 Recommendation Engine 負責產生實際計算結果。LLM 不直接猜測 GPS、距離或 ETA。

## Main Scenario

使用者詢問：

> 「我現在附近哪裡可以丟垃圾？」

系統預計執行以下流程：

1. 取得使用者授權的位置。
2. 搜尋附近且符合清運條件的候選收運點。
3. 取得垃圾車動態資料與資料時間。
4. 估計使用者走到各收運點所需的時間。
5. 估計垃圾車到達各收運點的 ETA。
6. 計算使用者是否還有足夠時間抵達。
7. 顯示推薦點、推薦理由、資料風險與備選點。

## System Architecture

```mermaid
flowchart TD
    U[User / Android App] --> A[LLM Agent / Orchestrator]
    A --> G[GIS Engine]
    A --> E[ETA Engine]
    A --> R[Recommendation Engine]
    D[Official API / Historical JSON] --> V[Data Acquisition & Validation]
    V --> G
    V --> E
    G --> R
    E --> R
    R --> A
    A --> O[Recommendation + Explanation + Map]
```

主要模組如下：

| Module | Responsibility | Status |
|---|---|---|
| Data Acquisition | 取得官方 API 與歷史 JSON 資料 | Verified（歷史匯入、每 5 分鐘即時收集） |
| Data Validation | 檢查時間、座標、欄位與資料新鮮度 | Implemented / Verified（部分） |
| GIS Engine | 搜尋附近收運點與估計步行時間 | Implemented / Verified（部分） |
| ETA Engine | 估計垃圾車到達時間與不確定性 | Implemented / Verified |
| Recommendation Engine | 計算可行性、排序與備選方案 | Implemented / Verified（部分） |
| LLM Agent / Orchestrator | 理解需求、協調工具與說明結果 | Implemented / Verified（部分） |
| User Interface | 呈現地圖、推薦結果與風險提示 | 網頁版 Implemented / Verified（部分）；Android App Implemented / Unverified |

採用**模組化單體架構（Modular Monolith）+ PostgreSQL/PostGIS**，已實作（`backend/`）。

P1 技術選型已於 2026-11-22 決定（細節見 [`docs/architecture/p1-tech-selection.md`](docs/architecture/p1-tech-selection.md)）：

| 項目 | 選擇 |
|---|---|
| Client | Android App（Jetpack Compose + MVI） |
| 地圖 | MapLibre + 國土測繪中心「臺灣通用電子地圖」 |
| 步行路線 | Valhalla pedestrian（OSM 路網） |
| Geocoding | 臺中市 GIS 門牌本地比對為主，TGOS 備援 |
| LLM | Claude API |
| Backend / DB | Python + FastAPI + PostgreSQL/PostGIS（Docker Compose） |

詳細架構草稿請參考：

- [System Design](DESIGN.md)
- [Modular Monolith Architecture](docs/architecture/modular-monolith.md)

## Data Sources

| Data | Intended Use | Status |
|---|---|---|
| [臺中市垃圾清運及資源回收車動態資訊](https://data.gov.tw/dataset/83558) | 車輛位置、路線、時間與速度資料 | Verified（`worker` 每 5 分鐘收集） |
| 歷史 JSON 資料 | ETA 統計、模型訓練與評估 | Verified（2026-10-05 起已匯入） |
| 收運點與清運時段資料 | 候選收運點查詢與清運條件判斷 | Verified（20,090 點） |
| 地圖／路徑服務 | 使用者步行時間估計 | Decided：Valhalla（OSM 路網） |

官方資料頁面目前標示提供 JSON 資料，主要欄位包含 `lineid`、`car`、`time`、`location`、`X`、`Y`、`SpeedValue` 與 `OverSpeed`，更新頻率為每 10 分鐘。

歷史資料與 API 使用相同格式，預計使用同一套 Data Ingestion 與資料模型處理。系統應區分：

- `observed_at`：資料描述的時間。
- `collected_at`：系統實際收到或匯入資料的時間。

由於資料更新間隔、資料延遲、座標品質與車輛停留狀態仍需驗證，系統不會把 ETA 描述成保證時間。

## Core Decision Logic

對每個候選收運點計算時間餘裕：

```text
slack = truck_ETA - walking_time - safety_buffer
```

其中：

- `truck_ETA`：垃圾車到達候選收運點的預估剩餘時間。
- `walking_time`：使用者步行到候選收運點的預估時間。
- `safety_buffer`：吸收資料延遲、預測誤差與行走差異的緩衝時間。
- `slack`：扣除風險後的剩餘時間。

`slack > 0` 不代表一定能趕上，只代表在目前資料與假設下具備可行性。

推薦時還需要考慮：

- 收運點是否在有效清運時段。
- 垃圾車是否已經離開。
- ETA 的不確定性。
- GPS 或動態資料是否過期。
- 是否有其他可行的替代收運點。

## MVP Scope

第一版預計聚焦下列功能：

- 附近收運點搜尋。
- 官方垃圾車資料匯入。
- 歷史 JSON 資料匯入。
- 使用者步行時間估計。
- 垃圾車 ETA Baseline。
- 時間餘裕計算。
- 可行收運點推薦。
- 備選收運點搜尋。
- 資料時間與不確定性提示。

### Non-Goals for v0.1

- 不承諾涵蓋臺中市所有路線或收運點。
- 不承諾提供秒級即時定位。
- 不保證垃圾車準時抵達。
- 不預先假定必須使用 Deep Learning。
- 不讓 LLM 自行推測 GPS、步行時間或 ETA。
- 不在資料可行性確認前承諾正式上線或推播服務。

## Current Status

| Area | Status | Notes |
|---|---|---|
| Architecture | Implemented | 模組化單體（FastAPI + PostGIS），Docker Compose 部署到 GCP VM，經 Cloudflare 對外 |
| Official Data | Verified | 收運點 20,090 個（19,479 有座標）；歷史 GPS 2026-10-05 起；`worker` 每 5 分鐘收即時 GPS |
| GIS Engine | Implemented / Verified（部分） | 附近收運點（PostGIS）、步行路線與時間（Valhalla，失敗改直線粗估） |
| ETA Engine | Implemented / Verified | GPS 判斷到點＋表定／歷史／今天遲到修正；有 `maybe_passed`（可能已過）狀態 |
| Recommendation Engine | Implemented / Verified（部分） | slack = `eta_low` − 步行 − 3 分；1 個主推薦＋最多 2 個備案 |
| LLM Agent | Implemented / Verified（部分） | `POST /chat`：Claude 用 3 個工具查資料再回答；真的 Claude 測過 30 多題 |
| Web UI | Implemented / Verified（部分） | `web/`（React + Vite），已上線；單元測試用假 API，2026-12-22 在線上版走過推薦、附近、步行、問答 |
| Android App | Implemented / Unverified | `android/`；模擬器走過主要流程，還沒在實體手機測 |
| Evaluation | Verified（ETA、推薦） | 結果見下方 [Evaluation](#evaluation) |

各模組的完整驗證紀錄見 [`DESIGN.md`](DESIGN.md) §13。

## Repository Structure

```text
GarbageGo/
├── AGENTS.md
├── CLAUDE.md
├── DESIGN.md
├── README.md
├── android/             # Android App（Jetpack Compose + MVI）
├── backend/             # FastAPI 後端（GIS、ETA、推薦、AI 問答、GPS 收集）
├── web/                 # 網頁版（React + Vite）
├── scripts/             # 資料匯入、Geocoding、部署腳本
├── docs/
│   ├── architecture/
│   ├── plans/
│   └── specs/
├── .agents/
├── .claude/
├── .env                 # Local only, ignored by Git
└── .gitignore
```

`.env` 僅供本機設定使用，不應放入 API Key、Token 或密碼以外的非必要敏感資訊，也不得提交至 Git。歷史 JSON 資料不建議直接提交至 repository，應另外管理並在文件中記錄來源與限制。

## Installation

用 Docker 跑資料庫與後端。需要 Git、Docker Desktop；要匯入資料或跑測試才需要 Python 3.12。

完整步驟（含 `.env` 設定、常見問題）見 **[Docker 使用說明](docs/docker-guide.md)**。

## How to Run

```powershell
copy .env.example .env               # 填帳號密碼，見 docs/docker-guide.md §3
docker compose up -d --build
curl.exe http://127.0.0.1:8000/health
docker compose logs -f worker        # 即時 GPS 收集：每 5 分鐘一行
```

`docker compose up` 會一起啟動 `worker`：每 5 分鐘抓臺中市垃圾車 GPS、寫進資料庫、重算今天的到點。只有電腦開著才收得到，關機那段補不回來。

| 要做什麼 | 看哪裡 |
|---|---|
| 還原開發資料（收運點、歷史到點，1 行指令） | `docs/docker-guide.md` §4 |
| App 怎麼接後端 | `docs/architecture/app-integration.md` |
| 上線測試（公開 `https` 網址） | `docs/docker-guide.md` §5 |
| 部署主機設定 | `docs/architecture/deploy-host.md` |
| 即時 GPS 收集 worker | `docs/specs/2026-12-11-gps-worker-design.md` |

### Android App

程式在 `android/`（Jetpack Compose + MVI，Android 8.0 以上）。需要 JDK 17 和 Android SDK 37.2（`platforms;android-37.2`）。

```bash
cd android
./gradlew assembleDebug        # APK 在 app/build/outputs/apk/debug/
./gradlew testDebugUnitTest    # 單元測試
```

- 預設連 `http://10.0.2.2:8000`，也就是模擬器看到的本機後端。
- 要連公開網址：在 App 的「出發位置 → 右上角齒輪」填入並套用；或在 `android/local.properties`（不進 Git）加一行 `garbagego.baseUrl=https://…` 再重新編譯。
- 設計、狀態對照和已知差異見 `docs/specs/2026-12-16-android-app-design.md`。

## Demo

線上版：**<https://garbagego.anjyue.com>**（手機、電腦都能開）

專題影片：**<https://youtu.be/27KS925MKRM>**（12 分 14 秒，簡報＋線上版操作，有字幕，旁白是 AI 語音）

| 推薦 | 附近收運點 | 步行路線 | 問 AI |
|:---:|:---:|:---:|:---:|
| <img src="docs/images/demo/home.png" width="200" alt="推薦頁：建議前往中美街 316 號，步行 1 分鐘，歷史推估 14:36–15:09 抵達"> | <img src="docs/images/demo/map.png" width="200" alt="地圖頁：最近 50 個收運點的地圖與列表"> | <img src="docs/images/demo/walk.png" width="200" alt="步行路線頁：走到中美街 316 號約 1 分鐘、38 公尺"> | <img src="docs/images/demo/chat.png" width="200" alt="AI 問答頁：回答晚上七點出門先去公益路 110 號，並附兩個備案"> |

截圖是 2026-12-22（週二）10:07 從線上版拍的，出發位置用西區的示範地點。畫面上的「GPS 已過期」是指負責那一站的車，最後一筆 GPS 停在 09:36，所以系統改用過去紀錄推估，並標出來提醒。

| 試試看 | 怎麼做 |
|---|---|
| 推薦去哪倒 | 先選出發位置（臺中市內），首頁會給 1 個主推薦＋備案，附步行時間、垃圾車預計幾點到、資料時間 |
| 附近收運點 | 看地圖和列表，點進去看一週時段和 ETA |
| 步行路線 | 在推薦或站點頁按「查看步行路線」 |
| 問 AI | 在「問清運」打字問，例如「我晚上七點出門，要去哪裡倒垃圾？」 |

**注意：**

- 臺中**星期日不收一般垃圾**，星期日打開會顯示「今天沒有收一般垃圾的點」，這是正確結果。要看推薦請在星期一～六。
- ETA 是估計，不保證垃圾車準時；畫面會標資料時間，GPS 過期時會提醒。
- 2026-12-20 從外部實測：`/api/health`、附近收運點、推薦、ETA、步行路線、AI 問答都有正常回應。

## Evaluation

離線評估用 2026-11-07 以後的 GPS 當測試段，每版規則只跑一次，沒有用它調參數。答案是從 GPS 偵測出來的到點，不是人工記錄。

| 項目 | 結果 | 詳細 |
|---|---|---|
| ETA 誤差 | 表定與歷史方法 MAE 約 5.0～5.4 分鐘 | [`docs/research/eta-evaluation.md`](docs/research/eta-evaluation.md) |
| ETA 誤判「車已經過了」 | 提前 10 分鐘問：19.3% → 6.7%（加入 `maybe_passed` 後；另有 11.5% 回「可能已過」） | 同上 §10 |
| 推薦趕上率 | 完整方法 99.9%，直線最近 93.6%（差 6.3 個百分點，95% 區間 5.5～7.1）；約 22% 的主推薦沒偵測到到點，不在分母內 | [`docs/research/recommendation-evaluation.md`](docs/research/recommendation-evaluation.md) |

以下是 Proposal 階段列的評估計畫，留作對照：

預計使用固定測試資料與歷史資料評估系統，並比較不同 ETA 方法：

- Schedule Baseline。
- 歷史平均 ETA。
- Distance / Speed Baseline。
- 後續評估的統計或 Machine Learning 方法。

預計評估指標包含：

- ETA MAE。
- ETA RMSE。
- 趕上率。
- 誤判率。
- 備案有效率。
- 資料過期識別率。
- API 失敗與降級處理結果。

誤判率、備案有效率、資料過期識別率、API 失敗與降級處理結果還沒有正式評估。

## Documentation

- [System Design](DESIGN.md)
- [Architecture](docs/architecture/)
- [Development Plans](docs/plans/)
- [Specifications](docs/specs/)
- [Project Instructions](AGENTS.md)

## Limitations

- 官方 GPS 更新間隔與延遲，限制 ETA 的精度；ETA 只是估計。
- 約 22% 的推薦點在測試段沒偵測到到點，趕上率不含這些點。
- 推薦目前「步行短的優先」，可能選到要等比較久的點（等待中位數約 55 分）。
- 即時 GPS 只有主機開著時收得到，停機那段補不回來。
- 沒有足夠資料時，系統必須顯示不確定性，而不是產生精確但沒有依據的結果。

## Future Work

- 用機器學習改良 ETA（例如分位數迴歸、分辨「路過」和「真的收運」）。
- 推薦排序同時考慮等待時間。
- 補 GIS 與 AI 問答的正式評估。
- 在實體手機上驗證 Android App。
- 再評估 RAG（清運規則檢索）的必要性。

## License

License 尚未決定。
