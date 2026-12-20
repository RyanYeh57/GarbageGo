# GarbageGo — System Design Document

> **Version:** v0.2  
> **Status:** Initial Draft / Proposed（P1 技術選型已決定）  
> **Last Updated:** 2026-11-22  
> **Project Type:** Domain AI Agent / AIoT / GIS / ETA Prediction  
> **Scope:** 臺中市垃圾清運收運點查詢與到點可行性推薦

## 1. Project Overview

### 1.1 Background

使用者需要在垃圾車抵達前走到適合的收運點。單純知道「最近的收運點」或「垃圾車預估抵達時間」，不一定能判斷現在出發是否來得及。

GarbageGo 預計整合垃圾車動態資料、收運點資料、GIS 空間分析、ETA 估計與使用者步行時間，提供具備原因說明及備案的推薦。

### 1.2 Core Research Question

> **使用者現在應該前往哪一個收運點，才最可能趕上垃圾車？**

### 1.3 Goals

1. 理解使用者的自然語言查詢與位置需求。
2. 搜尋附近且符合清運條件的候選收運點。
3. 估計垃圾車抵達候選點的時間，以及使用者到達該點的步行時間。
4. 根據時間餘裕、資料新鮮度及預測不確定性評估可行性。
5. 推薦適合的收運點，並在必要時提供備案。
6. 以地圖及繁體中文說明推薦理由與資料限制。

### 1.4 Non-Goals (v0.1)

- 不承諾涵蓋臺中市所有路線或收運點。
- 不承諾提供秒級即時定位或保證垃圾車準時抵達。
- 不預先假定必須訓練 Deep Learning 模型。
- 不以 LLM 自行推測 GPS、步行時間或 ETA 作為可靠數值來源。
- 不在資料可行性確認前承諾上線服務或實際推播。

## 2. User Scenarios & Requirements

### 2.1 Primary Scenario

**使用者提問：**「我現在附近哪裡可以丟垃圾？」

預期流程：

1. 取得使用者授權的位置，必要時詢問清運需求。
2. 查詢附近候選收運點及其清運時段。
3. 取得可用的垃圾車動態資訊與資料更新時間。
4. 估計使用者步行時間及垃圾車到點 ETA。
5. 計算時間餘裕並判斷可行性。
6. 輸出推薦點、理由、風險與備選點。

### 2.2 Alternative Scenarios

- **垃圾車已離開：**排除已無法趕上的候選點，搜尋後續收運點或其他路線。
- **GPS 過期或缺失：**顯示資料不足，改以明確標示的排程資訊提供保守建議。
- **使用者未授權定位：**允許手動輸入地址或指定地點（是否實作待確認）。
- **沒有可行候選點：**明確告知目前無法確認可趕上的方案，不製造虛假的推薦。

### 2.3 Initial Functional Requirements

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
| FR-09 | 地圖與文字結果呈現 | Implemented / Unverified：網頁版、Android App |
| FR-10 | 資料更新時間與不確定性提示 | Implemented / Verified（部分）：ETA 回 `eta_low`／`eta_high`、`data_time`、`status` |

### 2.4 Non-Functional Requirements

- **Correctness:** 清楚區分預定時間、估計時間及實際觀測時間。
- **Explainability:** 每筆推薦應可追溯至資料與計算依據。
- **Resilience:** 外部資料缺失或服務失敗時提供合理降級行為。
- **Privacy:** 使用者定位僅在必要且經授權的範圍內使用。
- **Maintainability:** 模組職責清楚，外部服務可替換。
- **Testability:** ETA、GIS 與推薦邏輯能以固定測試資料驗證。

## 3. Proposed System Architecture

> **Status:** Implemented；模組化單體架構與 PostgreSQL/PostGIS 已於 2026-11-22 P1 技術選型確認（見 §10），各模組實作與驗證狀態見 §13。
>
> 詳細架構草稿請參考 [`docs/architecture/modular-monolith.md`](docs/architecture/modular-monolith.md)；v1 實作版架構（資料夾、模組介面、資料表、API、部署）見 [`docs/architecture/backend-architecture.md`](docs/architecture/backend-architecture.md)。

```mermaid
flowchart TD
    U[User / Android App / Web] --> A[LLM Agent / Orchestrator]
    A --> G[GIS Engine]
    A --> E[ETA Engine]
    A --> K[Domain Knowledge / RAG]
    G --> R[Recommendation Engine]
    E --> R
    K --> A
    A --> R
    R --> A
    A --> O[Explanation + Map + Alternatives]
    D[Data Acquisition & Validation] --> G
    D --> E
    D --> K
```

### 3.1 Module Responsibilities

| Module | Responsibility | Boundary / Notes | Status |
|---|---|---|---|
| LLM Agent / Orchestrator | 意圖理解、工作流程協調、工具調用、結果說明 | 不直接捏造 GIS / ETA 數值 | Implemented / Verified（部分） |
| Data Acquisition | 串接、驗證、標準化外部資料 | 記錄來源、時間戳與失敗原因 | Verified |
| GIS Engine | 收運點搜尋、空間關係與路徑分析 | 步行路徑應使用適當路網而非僅直線距離 | Implemented / Verified（部分） |
| ETA Engine | 估計車輛到達指定收運點的時間 | 模型依資料品質選型；需提供不確定性 | Implemented / Verified |
| Recommendation Engine | 計算可行性、排序、備案 | 不只依最近距離排序 | Implemented / Verified（部分） |
| Domain Knowledge / RAG | 檢索清運規則、例外與來源 | RAG 不取代 ETA 預測模型 | Planned |
| User Interface | 文字對話、地圖、風險提示 | Android App（Jetpack Compose + MVI，`android/`）與網頁版（React + Vite，`web/`），地圖用 MapLibre | Implemented / Unverified |

### 3.2 Initial Architecture Direction

第一版初步採用**模組化單體架構（Modular Monolith）+ PostgreSQL/PostGIS**。系統先以一個可部署的 Backend 應用程式承載 Data Acquisition、GIS、ETA、Recommendation 與 API 等模組，模組之間透過明確介面溝通，但不預先拆成微服務。

PostgreSQL 預計儲存路線、車輛、收運點、排程與觀測資料；PostGIS 預計支援附近收運點、車輛位置與使用者位置的空間查詢。官方 API 與歷史 JSON 預計轉換成同一套標準資料模型，並保留原始 JSON 以便追查與重新處理。

這是 Proposal 階段的架構方向，不代表相關功能已實作，也不代表所有技術選型已完成核准。正式採用前，仍需驗證資料欄位、座標系統、資料量、查詢需求與部署成本。

## 4. Data Sources & Data Flow

### 4.1 Candidate Data Sources (Not Yet Validated)

| Source | Intended Use | Verification Required | Status |
|---|---|---|---|
| 臺中市垃圾車動態 OpenData（候選：<https://data.gov.tw/dataset/83558>） | 車輛位置、時間、速度等資訊 | API 可用性、欄位、座標系統、更新頻率、授權 | To Verify |
| 臺中市定時定點清運資料（候選：<https://data.gov.tw/dataset/84004>） | 收運點、路線與排程 | 站點識別、時段、車輛關聯、更新週期、授權 | To Verify |
| 地圖／路徑服務（待選） | 步行路網與時間估計 | API 配額、費用、服務條款、涵蓋範圍 | To Decide |
| 歷史 GPS 軌跡（待確認） | ETA 模型訓練與評估 | 是否可取得、資料量、頻率、保存與合法性 | To Verify |
| 清運規則與官方公告（待整理） | Domain Knowledge / RAG | 來源權威性、有效日期、例外處理 | To Verify |

**資料可行性風險：**若動態資料更新間隔過長，可能無法可靠重建短暫停靠時間，也可能限制即時 ETA 精度。必須先進行資料盤點與實測，不可預設資料足夠。

### 4.2 Conceptual Data Flow

1. 使用者輸入查詢與位置。
2. Data Acquisition 取得清運點、排程及可用動態資料。
3. 資料驗證與標準化：時間、座標、路線／車輛／站點關聯。
4. GIS Engine 產生候選點與步行時間。
5. ETA Engine 對候選點估計車輛到達時間。
6. Recommendation Engine 計算時間餘裕、可行性與備案。
7. LLM Agent 根據工具結果生成有依據的說明。
8. UI 呈現地圖、推薦、時間戳與風險提示。

## 5. Core Decision Logic (Conceptual)

### 5.1 Time Feasibility

對每個候選收運點 `s`：

```text
slack(s) = truck_ETA(s) - walking_time(s) - safety_buffer(s)
```

其中：

- `truck_ETA(s)`：垃圾車距離抵達候選點的預估剩餘時間。
- `walking_time(s)`：使用者步行至候選點的預估時間。
- `safety_buffer(s)`：用於吸收資料延遲、預測誤差及行走差異的緩衝時間。
- `slack(s)`：扣除緩衝後的剩餘時間；正值不等於保證能趕上。

**初步規則：**先排除不符合清運條件或已明確錯過的候選點，再考量時間餘裕、風險、步行負擔與資料品質進行排序。實際權重與閾值需透過實驗決定。

### 5.2 Recommendation Pseudocode (Draft)

```text
01  INPUT: user_location, user_request, query_time
02  intent <- understand_request(user_request)
03  stops <- find_candidate_stops(user_location, intent)
04  IF stops is empty: RETURN no_candidate_result
05  live_data <- get_truck_data_with_timestamp()
06  FOR EACH stop IN stops:
07      walk <- estimate_walking_time(user_location, stop)
08      eta <- estimate_truck_arrival(stop, live_data)
09      quality <- assess_data_freshness_and_uncertainty(eta, live_data)
10      IF required data is insufficient:
11          mark stop as uncertain; CONTINUE
12      slack <- eta.remaining_minutes - walk.minutes - safety_buffer(quality)
13      evaluate feasibility and explanation for stop
14  rank feasible candidates using defined criteria
15  IF no feasible candidates: search alternatives or report uncertainty
16  RETURN ranked recommendations, alternatives, evidence, timestamps
```

> 上述為研究與設計用 Pseudocode，不代表已完成或驗證演算法。

## 6. ETA Approach & Model Selection

**目前不預先指定模型。** 先完成資料可行性評估，再選擇適當基準與進階方法。

### 6.1 Candidate Baselines

- **Schedule Baseline:** 依官方預定收運時間推估。
- ~~**Distance / Speed Baseline:** 使用路線距離與可用速度資料估計。~~ 2026-12-07 改成「今天遲到修正」：GPS 速度欄幾乎都是 0、也不知道車的路線，改看這台車今天經過的點比平常晚多少，把平常時間整段往後推（`docs/specs/2026-12-07-eta-design.md` §3.2）。
- **Historical Statistical Baseline:** 這個點同一個星期幾、最近 8 週偵測到的到點時間平均（至少 3 筆）。

**v1 已實作（2026-12-07）：** 上面三種，加上用 GPS 判斷「車到點」（兩筆 GPS 之間內插）。設計見 `docs/specs/2026-12-07-eta-design.md`，回補與校正見 `docs/research/eta-arrivals.md`，評分見 `docs/research/eta-evaluation.md`。

### 6.2 Candidate Advanced Models

- Regression / Tree-based ML（視特徵與資料量評估）。
- Sequence Models（僅在具備足夠且可靠的連續軌跡資料時考慮）。
- Hybrid Model（排程、即時觀測、歷史資料與規則整合）。

### 6.3 Model Constraints

- 不得將未取得的歷史資料視為已存在。
- 模型需明確區分訓練、驗證與測試資料，並避免時間洩漏。
- 對過期 GPS、缺失資料、路線異常及節假日情況提供降級策略。
- 輸出應包含 ETA、資料時間及可行時的不確定性估計。

## 7. Domain Knowledge & RAG

可能納入：

- 一般垃圾與資源回收的收運規則。
- 不同清運路線、時段、停靠點的規則與例外。
- 停收、改線、臨時公告及特殊日期資訊。
- 官方資料欄位說明與資料使用限制。

RAG 的任務是**檢索與引用規則**，不是取代 GIS 路徑計算或 ETA 模型。正式建置前需確認文件來源、更新機制、索引方式與引用格式。

## 8. Evaluation Plan (Proposed)

| Evaluation Target | Candidate Metrics | Comparison / Method |
|---|---|---|
| ETA Accuracy | MAE、RMSE、誤差分布 | Schedule / Historical / 今天遲到修正（`docs/research/eta-evaluation.md`） |
| Recommendation Feasibility | 趕上率、誤判率、備案有效率 | 最近點策略 vs 時間可行性策略（`docs/research/recommendation-evaluation.md`） |
| GIS & Walking | 路線合理性、步行時間誤差 | 路網估計與實際／可信參考資料比較 |
| System Reliability | API 失敗處理、資料過期識別、回應時間 | 測試情境與故障注入 |
| Agent Quality | 工具調用正確性、資訊可追溯性、錯誤說明 | 測試問題集與人工檢核 |

**實驗原則：**僅在取得資料與完成實驗後填入實際數值；不得將預期成果當作已驗證結果。

### 8.1 GPS 資料切分（ETA 評估用，2026-11-24 決定）

依時間切，不隨機切，避免時間洩漏（§6.3）。

| 段落 | 時間（臺北） | 用途 |
|---|---|---|
| 開發段 | 2026-10-05 ～ 2026-11-06 | 設計 ETA 方法、調參數、做分析，可以隨意看 |
| 測試段 | **2026-11-07 00:00 以後的全部資料**（含之後新收集的） | 只在最後打分數時用。**設計方法時不能看、不能拿來調參數** |

- **為什麼切在 11-07：** 2026-11-06 23:32 起才改成每 5 分鐘抓一次，之前是每 10 分鐘。測試段資料較細，到點時間判斷較準。
- **測試段目前的天數（2026-11-24）：** 11-07～11-18 共 12 天（11-19 只到 06:52，沒有晚上的收運）。扣掉不收運的週三、週日：週一、二、六各 2 天，**週四、週五各只有 1 天**。
- **新收集的 GPS 都算測試段**，可以補足天數。部署主機完成後（Task 7）恢復收集。
- 天數夠不夠，等到點紀錄（`stop_arrivals`）做出來、知道每天有幾筆再判斷。報告要寫實際用了哪幾天。
- Demo 若沒有即時 GPS，可以用 API 的 `at` 參數重播歷史資料（`docs/architecture/backend-architecture.md` §6），但要說明是重播。

## 9. MVP Scope & Milestones

### Phase 0 — Research & Feasibility (Done，文獻表除外)

- [x] 確認官方資料集可取得、欄位、更新頻率與授權。
- [x] 確認路線、車輛與收運點能否可靠對應（GPS 判斷到點，`stop_arrivals`）。
- [x] 決定 MVP 區域及少量代表性路線（最後做臺中全市）。
- [ ] 蒐集文獻並建立 Article Summary Table。
- [x] 透過 Superpowers Brainstorming 確認設計與技術選型。

### Phase 1 — Core Prototype (Done)

- [x] 收運點與 GIS 查詢。
- [x] 排程或簡單 ETA Baseline。
- [x] 步行時間與時間餘裕計算。
- [x] 候選點推薦與備案。
- [x] 最小可行的地圖及文字介面（網頁版、Android App）。

### Phase 2 — Agent & Model Improvement (Done，RAG 與 ML 不做)

- [x] LLM 工具調用與可解釋結果。
- [ ] 視需要加入 RAG（期末不做）。
- [x] 依資料品質導入或改善 ETA 模型（今天遲到修正、`maybe_passed`；機器學習改良列為未來工作）。
- [x] 增加異常與資料過期處理。

### Phase 3 — Evaluation & Delivery (In Progress)

- [x] Baseline 與改良方法比較（ETA 3 種方法、推薦 4 種方法）。
- [ ] 完成實驗、限制分析與報告（實驗已完成，論文未寫）。
- [ ] 完善 README、DESIGN、Proposal、簡報與 Demo（線上版已上線、README 已更新；簡報有初稿）。

## 10. Technology Decisions

> P1 選型細節、比較與來源見 [`docs/architecture/p1-tech-selection.md`](docs/architecture/p1-tech-selection.md)（2026-11-22 決定）。

| Decision | Current State | Selection Criteria |
|---|---|---|
| Application architecture | Decided: Modular Monolith | 模組邊界、測試性、部署與未來拆分成本 |
| Backend framework | Decided: Python + FastAPI | 熟悉度、API 開發效率、ML 整合、部署 |
| Client / UI | Decided: Android App（Jetpack Compose + MVI；2026-12-16 由 MVVM 改） | App 只呼叫後端 API，API Key 留在後端 |
| Map rendering | Decided: MapLibre（`maplibre-compose`）+ 國土測繪中心「臺灣通用電子地圖」 | zoom 16 以上與 App 使用授權待向國土測繪中心確認 |
| Database / Spatial DB | Decided: PostgreSQL + PostGIS（Docker Compose） | 空間查詢、資料規模、部署成本 |
| Geocoding | Decided: 臺中市 GIS 門牌本地比對為主，TGOS 備援 | 試跑 95.6% 有座標（Unverified），見 `docs/research/geocoding-local-match-trial.md` |
| ETA modeling stack | Undecided（W4 Baseline 後決定） | 資料品質、Baseline 成效、可解釋性 |
| Walking route provider | Decided: Valhalla pedestrian（OSM 路網，FOSSGIS 公開伺服器；備案自架） | 台中涵蓋率、步行路網、費用與配額 |
| LLM provider / orchestration | Decided: Claude API，官方 SDK tool calling，不用 Agent 框架 | Tool Calling、成本、測試能力 |
| RAG / vector store | Undecided（W8 選做） | 是否確有檢索需求、資料量、維護成本 |
| Web client | Decided: React + TypeScript + Vite + MapLibre GL JS（`web/`，2026-12-17） | 和 Android 共用後端 API；同網域代理，後端不用開 CORS |
| Deployment | Proposed: Single application + database | Demo 需求、成本、API 金鑰安全 |

**Decision Rule:** 重大技術選型先進行 Brainstorming，確認後再更新本表及對應 Specification；遵循 KISS / YAGNI，避免過早引入大型依賴。

## 11. Risks & Open Questions

1. **Data Availability:** 官方即時資料是否穩定可用？是否可長期保存歷史觀測？
2. **Update Latency:** GPS 更新頻率是否足以支援到點預測？
3. **Entity Matching:** 路線、車輛、站點與時刻能否可靠關聯？
4. **Ground Truth:** 如何取得真實到點時間供 ETA 評估？
5. **Walking Accuracy:** 如何取得可靠的步行路線與時間？
6. **Cold Start:** 無歷史資料的路線如何估計 ETA？
7. **Fallback:** 資料缺失或不確定時，如何避免錯誤推薦？
8. **Privacy:** 如何處理定位權限、記錄及資料保存？
9. **Research Gap:** 如何與既有垃圾車查詢與 ETA 服務明確區隔？
10. **MVP Feasibility:** 哪些行政區與路線最適合先驗證？
11. **84004 表定資料過時（2026-11-24 記錄）：** 84004 是「不定期更新」，我們只匯入一個固定版本（v1，2026-11-16 下載，sha256 見 `docs/research/geocoding-local-match-trial.md` §8），**沒有自動檢查新版本**。臺中市改了路線或時段，App 會顯示舊的時段，ETA 退回表定時間時也會跟著錯。
    - **影響：** 專題只做 4 週，路線剛好在這段時間改的機會不大；但一改就會整區錯。
    - **減輕：** ETA 優先用即時 GPS 和歷史到達時間（`docs/architecture/backend-architecture.md` §4），表定時間是最後才用的。
    - **Demo 前手動檢查：** 重新下載 84004，比對 sha256 和 v1 是否相同（PowerShell：`Get-FileHash <檔案> -Algorithm SHA256`）。不同就是新版本，要決定換不換（換版本要整批重建，見 `docs/plans/2026-11-22-team-setup-checklist.md` §2.4）。
    - **未實作的可能做法：** 如果某些點的實際到達時間長期偏離表定時段，可能代表路線改了。要等到點紀錄（`stop_arrivals`）做出來才能評估。

## 12. Documentation & Development Workflow

本文件記錄系統設計與決策；開發行為以根目錄 `AGENTS.md` 為準。

```text
Read AGENTS.md + DESIGN.md
          ↓
Understand requirements / inspect specs
          ↓
Superpowers Brainstorming (new features / major changes)
          ↓
User confirms design
          ↓
Update docs/specs/ + DESIGN.md
          ↓
Superpowers writing-plans → docs/plans/
          ↓
TDD / Implementation
          ↓
Verification / Review
          ↓
Update documentation and implementation status
```

- **`README.md`:** 專案介紹、安裝、執行與 Demo。
- **`docs/specs/`:** 詳細需求與驗收條件。
- **`docs/plans/`:** Superpowers 開發計畫。
- **`docs/architecture/`:** 細部架構圖、Flowchart 與 Pseudocode。
- **`docs/research/`:** 論文、資料來源及研究紀錄。
- **`docs/proposal/`:** 期末專題 Proposal 內容。

## 13. Implementation Status

| Area | Status | Notes |
|---|---|---|
| Requirements | Implemented | FR-01～FR-10 都有實作，驗證程度見 §2.3 |
| Architecture | Implemented | 模組化單體（FastAPI + PostGIS），Docker Compose；部署見下方 Deploy 列 |
| Data Sources | Verified | 84004 收運點／時段、83558 GPS（歷史＋即時），見下方 Data Ingestion 各列 |
| Backend API Skeleton | Verified | FastAPI + Docker Compose + `/health`；7 支 API 依 `backend/app/api/schemas.py` 回**固定假資料**（2026-11-24 pytest 與 Docker 實測）。欄位待與做 App 的人確認 |
| Database Schema | Verified | 4 張表 + Alembic `0001`，`api` 啟動時自動 migrate（2026-11-24 pytest 與 Docker 實測）。`0002` 加 `stop_arrivals.evidence_at`（2026-12-07 pytest 與本機 DB 實測；2026-12-08 改成有舊資料也能升級）。`0003` 加 `stop_arrivals (service_date, car)` 索引（2026-12-08 pytest 與本機 DB 實測）。`0004` 加 `stop_arrivals.early_pass_at`（2026-12-10 本機重新回補 345,064 筆實跑） |
| Data Ingestion：84004 + 座標 | Verified | 20,090 點、19,216 有座標、81 筆 `suspect`（2026-11-24 實跑，見 `docs/research/geocoding-local-match-trial.md` §8）。座標本身仍未人工核對 |
| Data Ingestion：歷史 GPS | Verified | 1,710,839 筆，2026-10-05～2026-11-19（2026-11-24 實跑，見 `docs/research/opendata-api-check.md` §3）。即時收集 worker：Verified（2026-12-11），見下一列 |
| Data Ingestion：即時 GPS worker | Verified | `backend/app/modules/ingestion/worker.py`＋compose `worker` 服務：每 5 分鐘（:02、:07…）抓 83558 → 寫 `vehicle_observations`（`source='api'`）→ 重算今天的 `stop_arrivals`，同一個交易。2026-12-11 實跑：13:04～13:37 共 8 輪，每輪新增 228～621 筆、`max(observed_at)` 持續前進，今天到點 34 → 241 筆，`/health` 落後約 3 分，ETA 回 `passed`；停 api／停 worker 互不影響，Docker 重開後自動恢復。實跑時發現兩個問題，都已修正並補單元測試：13:07、13:12 這兩輪重複抓了一次（等待提早醒來，ef679a6）；一筆怪資料（速度 `inf`、NUL 字元）會讓整輪寫入失敗（8787ee8）。修正後 13:56～14:07 又實跑 4 輪，沒有重複，每輪新增 291～312 筆，今天到點增加到 511 筆。電腦或 Docker 關著的時段收不到、也補不回來（12:05～13:04 就是這樣）。舊收集程式尚未停（`docs/specs/2026-12-11-gps-worker-design.md`） |
| `d1`～`d7` 星期對應 | Verified（部分推論） | = 星期一～日（GPS 驗證，見 `opendata-api-check.md` §10.1）。`d2`、`d4`、`d5`、`d6` 有直接證據；`d1` 證據弱；`d3`、`d7` 無法直接驗證，是推論 |
| Deploy Host + Tunnel | Implemented / Unverified | `docker-compose.yml` 的 `tunnel` 服務（Quick Tunnel，`--profile tunnel`）。2026-11-25 在試用主機測通 `https` `/health`（電腦端＋手機行動網路）；重開機測試與備份要等正式部署主機（試用主機設定不能改）。操作見 `docs/architecture/deploy-host.md` |
| Deploy：GCP VM | Implemented / Verified（部分） | 單台 Compute Engine VM（`e2-small`、`asia-east1-b`）跑同一份 `docker-compose.yml`，開機腳本 `scripts/deploy/gcp-startup.sh`。2026-12-16 實測：VM 內 `/health`、`/routes/walk` 正常，`worker` 每輪抓到 662 筆 GPS，VM 重開機後 49 秒內 `/health` 自己恢復；沒有開入站的埠，SSH 只走 IAP。對外 `https` 網址：新增 `tunnel-named` 服務（Cloudflare 帳號 tunnel，`TUNNEL_TOKEN`），2026-12-16 放上真的 token，從一台電腦測通 `/health`，VM 重開機後約 34 秒自己恢復；手機行動網路還沒測。還原開發資料、備份、`ANTHROPIC_API_KEY` 還是 Planned（`docs/architecture/deploy-gcp.md`）。**2026-12-20 從外部打公開網址 `https://garbagego.anjyue.com`**：`/api/health` 正常（GPS 是當天的）、附近收運點回 50 點、推薦（2 秒，主推薦＋2 備案）、ETA（`live`）、步行路線（`valhalla`）、AI 問答（5 秒，真的 Claude）都正常，所以正式環境已經有收運點資料和 API Key；還原方式由管主機的人處理，本文件沒記錄。備份仍 Planned |
| GIS Engine | Implemented / Verified（部分） | `GET /stops/nearby` 換成真資料（`backend/app/modules/gis/service.py`）：PostGIS 直線距離、最多 50 點、不回 `suspect`、TGOS 座標當 `approx_nearby_number`、國定假日不標時段（2026-12-07 pytest 與本機 2 萬點實測）。`GET /stops/{id}` 也換成真資料：沒座標或 `suspect` 回 404、沒車牌回 `""`（2026-12-07 pytest 與本機實測）。`GET /routes/walk` 接 Valhalla，失敗或超過 5 秒改直線粗估 `fallback`（2026-12-07 pytest 與真 Valhalla 實測）。多點步行時間 `walk_times`：Valhalla `/sources_to_targets` 一次算多點，整批失敗或單點走不到改直線粗估（2026-12-08 pytest 與真 Valhalla 實測） |
| ETA Engine | Implemented / Verified | `backend/app/modules/eta/`：GPS 內插判斷到點（只算表定 −30／+45 分內的經過；本機回補 345,064 筆）、表定／歷史平均／今天遲到修正、狀態判斷；`GET /stops/{id}/eta` 換成真資料（2026-12-07 pytest 與本機實測）。2026-12-08 改到點規則後的測試段評分：表定與歷史 MAE 約 5.0～5.4 分，遲到修正最差；到點前 10 分鐘問的「誤判已過」22.5% → 16.9%（表定；遲到修正 19.3%）。**2026-12-10 新增 `maybe_passed`（可能已過）**：常繞回來的點車提早經過、或沒看到車但已超過 `eta_high` 時，先回 `maybe_passed`，到表定結束 +45 分才回 `passed`；推薦不選它（`stop_arrivals.early_pass_at`、migration 0004；單元測試＋離線評分，Implemented / Verified）。測試段只跑一次、沒調參：提前 10 分的硬「誤判已過」遲到修正 19.3% → 6.7%、表定 16.9% → 15.5%；另有 11.5%（遲到修正）／1.4%（表定）回 `maybe_passed`，那是「不確定」，不算答對。到點後 10 分「說沒過」仍是 0.0%。開發段後 2 週已用來挑參數；沒偵測到到點的（點、日期）測不到規則 B 的代價。App 已處理這個新值（2026-12-16，`android/`）。見 `docs/research/eta-evaluation.md` §10。即時 GPS 由 worker 每 5 分鐘更新（2026-12-11 起） |
| Recommendation Engine | Implemented / Verified（部分） | `POST /recommendations` 換成真資料（`backend/app/modules/recommendation/service.py`）：附近點 → ETA → Valhalla 一次算最近 10 點的步行（失敗改直線）→ slack = `eta_low` − 步行 − 3 分 → 可行的點依步行短、資料新排序，1 個主推薦 + 最多 2 個備案；全部不可行回 `message`（2026-12-08 pytest 171 passed；本機開發 DB + 公用 Valhalla 手動打一次，1.74 秒）。趕上率離線評估（2026-12-15，測試段只跑一次、沒調參）：`full` 99.9%、直線最近 93.6%，差 6.3 個百分點（95% 區間 5.5～7.1）；只算有偵測到點的主推薦（約 22% 沒有）；等待中位數約 55 分、P90 約 4.5 小時（`docs/research/recommendation-evaluation.md`） |
| LLM Agent | Implemented / Verified（部分） | `POST /chat`：Claude Haiku 5.5 呼叫 `recommend_stops`、`nearby_stops` 兩個工具，最多 3 輪；Mock 測試通過。2026-12-16 第一次用真的 Key 在正式後端問 1 題，3.2 秒回答、沒有編造站點；當時正式後端沒有收運點，有資料時的回答還沒測過（`docs/specs/2026-12-08-chat-design.md`）。**2026-12-17 新增第 3 個工具 `day_schedule`**：查 2026-10-05 到今天 +7 天任一天附近點幾點到，每站標 `actual`（GPS 紀錄）／`estimated`（推測，過去沒紀錄或未來）／`seen`（常繞回來的站提早路過、之後沒有 GPS，不確定是不是收運那次）／`none`（今天還沒有紀錄；今天只回報已發生的事，並附 GPS 最新時間）；pytest 351 passed，同樣只有 Mock Claude，真的 Claude 會不會選對工具、算對日期還沒驗證（`docs/specs/2026-12-17-chat-day-schedule-design.md`）。**2026-12-18**：`recommend_stops` 加 `depart`（今天幾點才出發，從那時開始算來不來得及）；使用者只說一個時間、沒說是出發還是倒完時，Claude 先反問；問別的地方（例如逢甲）時說只能查現在位置附近；不答應工具做不到的事、不問「要不要我…」；推薦要講「以走路計算」（沒有交通工具選項）；用 depart 查不到時 message 會給最晚出發時間，Claude 不自己編；pytest 379 passed；2026-12-18 用真的 Claude（Haiku 5.5）打過 10 題範例問題，工具選擇正確，反問本身還沒用真的 Claude 測（`docs/specs/2026-12-18-chat-depart-time-design.md`）。**2026-12-18 加對話紀錄**：`/chat` 多選填 `history`（最近 5 輪問答，後端不存），Claude 照前面的對話理解「那 19:30 呢」「出發」，但數字一律重查；pytest 387 passed（Mock Claude）（`docs/specs/2026-12-18-chat-history-design.md`）。2026-12-19：prompt 要求只用純文字、不用 Markdown（網頁把 `**粗體**`、表格符號原樣顯示）；pytest 388 passed（Mock Claude）。同日：`nearby_stops` 說明與 prompt 寫明今天的資源回收表定時段（`kind = recycle`）可以查，修正 Claude 先說查不到、下一輪又改口；pytest 391 passed（Mock Claude），真的 Claude 問一次有直接用 `nearby_stops` 回答。同日：prompt 要 Claude 先講 `primary`（App 標題和按鈕指向它），後端回傳前刪掉 `**`、反引號、`#` 標題符號，prompt 要求每一句都用繁體中文；pytest 394 passed（Mock Claude），真的 Claude 30 題：主推薦先講、無 Markdown 符號，修好後的 10 題沒有簡體字。同日：prompt 要 Claude 不在回答裡提「工具」、沒有趕得上的車時不給「早點出門」「改去別處」這類空泛建議；pytest 396 passed（Mock Claude），真的 Claude 8 題針對性測試全過、31 題回歸 30 過（沒過的 1 題是追問本身有歧義，Claude 反問是對的） |
| RAG | Planned / Optional | 依實際需求確認 |
| UI / Map | Implemented / Unverified | Android App（`android/`）：Figma 21 個畫面，接 7 支 API。2026-12-16：81 個單元測試通過（假 API／MockWebServer）、lint 0 錯誤；用假後端在 Android 14 和 Android 8 模擬器走過主要流程，Android 14 上逐一看過 7 種 ETA 狀態、不認得的值和錯誤畫面。線上 API 實測 `/health`、空清單、沒有推薦、`/chat` 503；線上沒有收運點資料，有推薦結果的流程和步行路線改用本機後端＋真資料（2026-11-17）驗證；設定 Key 後在 App 看過 1 題真的 AI 回答（當時查無站點）；還沒在實體手機測過（`docs/specs/2026-12-16-android-app-design.md`） |
| Web UI | Implemented / Unverified | `web/`：Figma 畫面的網頁版，手機寬度照設計稿，960px 以上改成左側導覽列＋內容＋固定地圖。2026-12-17：65 個單元與畫面測試通過（假 API）；無頭 Chrome 用本機後端＋真資料走過主要流程，用假資料看過全部 ETA 狀態與錯誤畫面。容器已部署到 GCP VM，經 Cloudflare 的公開網址測通；正式資料庫沒有收運點，有資料的流程還沒在正式環境測過（`docs/specs/2026-12-17-web-app-design.md`）。2026-12-18：問答頁改成對話紀錄，一輪一輪往下排，送最近 5 輪給 `/chat`，回到問答首頁就清掉；72 個測試通過（假 API）（`docs/specs/2026-12-18-chat-history-design.md`）。2026-12-19：回答頁底部改成真的輸入框，直接在同一頁接著問；修好新版 Chrome 按「再問一個」整頁空白；74 個測試通過（假 API），本機 Chrome 用真的 Claude 走過接著問。2026-12-19：出發位置存在分頁的 sessionStorage，重新整理還在、關掉分頁就清掉（使用者確認，AGENTS.md §9.4）；沒位置點「問清運」先去選位置，選好回問清運；91 個測試通過（假 API）。2026-12-19：AI 回答有推薦站點時，回答頁直接放「查看步行路線」；93 個測試通過（假 API）。2026-12-20：公開網址的後端 API 從外部實測都正常（見 Deploy：GCP VM 列）；正式環境的網頁畫面還沒用瀏覽器走過 |
| Evaluation | Implemented / Verified（ETA、推薦） | ETA：測試段 115,742 筆偵測到點 × 提前 10／30／60 分（另問到點後 10／30 分算「漏報已過」）× 3 種方法；每題只用問題時間以前的 GPS 重新判斷今天的到點（2026-12-08 改到點規則後重跑，附誤差分布與提前時間曲線圖，`docs/research/eta-evaluation.md`）。2026-12-10 加 `maybe_passed` 後重評：硬誤判已過和可能已過分開算；開發段改版前後各跑一次（驗收三項通過），測試段只跑一次、沒調參（`eta-evaluation.md` §10）。答案是偵測出來的，不是人工記錄。推薦：測試段 5,000 題假使用者（收運點旁 100～400 m、表定前 0～60 分發問）× 4 種方法（直線最近／表定／歷史／完整 ETA），以偵測到點判斷趕不趕得上，95% 區間以日期為單位重抽（`backend/app/modules/recommendation/evaluate.py`、`docs/research/recommendation-evaluation.md`）。GIS、Agent 評估仍是 Planned |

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
