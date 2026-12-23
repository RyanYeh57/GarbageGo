# GarbageGo — DIC3 專題解析報告（期末版）

> 格式依 2026-12-15 使用者提供的範例：Part 1 = NotebookLM 解析 PDF + ChatGPT Infographic；Part 2 = 中文 A–F Abstract + 摘要 + 關鍵字；Part 3 = 英文 IEEE Abstract + Index Terms。
>
> **數字來源**：成果數字取自 `docs/research/eta-evaluation.md`、`docs/research/recommendation-evaluation.md`、`docs/research/eta-arrivals.md` 與論文 `docs/final/paper/main.tex`，與論文一致。優勢比較取自期末簡報 `docs/final/slides/index.html` 第 5、7、9、10、18、20 頁。外部數字附來源編號，見文末「引用」。
>
> 與 Proposal 版的差別：Proposal 寫「預期成果」，本版改為**實際結果**；slack 公式改成與程式碼一致（沒有 λ、γ 項）；沒有評估的部分明確標示「未評估」。

---

## Part 1 — NotebookLM 解析 PDF 與 ChatGPT Infographic（組員操作）

### 1-1 NotebookLM：要上傳的來源

| # | 檔案 | 用途 |
|---|---|---|
| 1 | `docs/final/paper/main.pdf` | 主來源：方法與實驗結果 |
| 2 | 本檔案（Part 2、Part 3） | 摘要與優勢比較，避免 NotebookLM 自行改寫數字 |
| 3 | `docs/final/slides/GarbageGo-slides.pdf` | 架構圖、研究缺口表、評估圖 |
| 4 | `README.md` | 系統功能、Demo 網址 |
| 5 | `docs/research/eta-evaluation.md` | ETA 評估細節 |
| 6 | `docs/research/recommendation-evaluation.md` | 趕上率評估細節 |

在 NotebookLM 的「自訂」指示貼上：

```text
請以繁體中文產生「GarbageGo 期末專題解析」報告。
只使用來源中的數字，不要自行推估或補數字。
請包含：問題、與既有研究的差異、系統架構、方法、評估結果、限制與未來工作。
評估結果照來源原文，並保留限制（例如 22.2% 結果未知、LLM Agent 未做正式評估）。
```

產出後存成 PDF（建議檔名：`GarbageGo-專題解析.pdf`）。

### 1-2 ChatGPT Infographic Prompt

```text
請幫我做一張直式資訊圖表（Infographic），主題是「GarbageGo：幫你找到趕得上的垃圾車收運點」。
語言：繁體中文。風格：乾淨、扁平，綠色與深灰為主色。
只能使用下面的文字與數字，不要新增任何數字。

【標題】GarbageGo：不找最近的點，找趕得上的點

【問題】
- 臺中多數垃圾要親手交給垃圾車，車只停一下
- 官方 App 會顯示車在哪、預計幾點到，但不告訴你「現在去哪個點來得及」
- 官方 App 在 App Store 只有約 2.6 星；最近 100 則評論有 71 則 1 星，其中 39 則在抱怨時間或到站不準

【我們的做法（4 步）】
1. 每 5 分鐘抓取政府開放資料的垃圾車 GPS
2. 從 GPS 偵測垃圾車「真的到過」哪個收運點
3. 估計到點時間並給一個範圍；不確定時誠實說「可能已經過了」
4. 用「時間餘裕」排序：最早可能到點時間 − 步行時間 − 3 分鐘緩衝 ≥ 0 才推薦

【和別人不一樣的地方】
- 在我們查過的研究中，還沒有人把「車幾點到」和「走過去要多久」放在一起算
- 只用公開資料，方法公開、可以重做
- AI 助手只負責聽懂問題，時間與地點都由系統計算，不讓 AI 自己編

【成果（測試期間 2026-11-07～11-19，每版規則只跑一次）】
- 趕上率：GarbageGo 99.9%，走最近的點 93.6%（多 6.3 個百分點）
- 錯誤說「車已經過了」：從 19.3% 降到 6.7%
- 測試資料：115,742 筆偵測到的到點紀錄、5,000 筆模擬查詢
- 已上線：網頁版與 Android App

【限制（小字）】
- 到點時間由 GPS 偵測，不是官方紀錄
- 22.2% 的推薦無法確認結果
- AI 助手與真實使用者尚未正式評估
```

---

## Part 2 — 中文 Abstract（A–F 結構）

### A. Attention Getter（動機）

臺中市多數家戶垃圾採「垃圾不落地」收運：市民在收運點等車，親手把垃圾交給停靠片刻的垃圾車。錯過了，只能把垃圾留到下一個時段，或提著垃圾趕去別的收運點。臺中市環保局的「台中垃圾清運大車隊」截至 2026 年 9 月涵蓋 29 個行政區、370 多條路線與 2 萬多個收運點，App 下載量接近 65 萬次 [1]，市民對清運資訊的需求一直都在。

### B. But（挑戰）

現有 App 回答「垃圾車幾點到」，但市民出門前真正想知道的是：「**我現在去哪個點，還趕得上？**」要回答這個問題，市民得自己找附近的收運點、比較時間、估算步行，再另外開地圖導航。能交垃圾的時間也很短：一般垃圾的收運時段有 77.3% 只有 5 分鐘以內（93,717 個時段，本組以資料集 [3] 統計）。官方 App 在 App Store 約 2.6 顆星（609 則評分）；最近 100 則評論中有 71 則 1 星，其中 39 則與時間不準或到站資訊錯誤有關 [4]。

要做出這個答案，有三個難處：

1. **表定時間不等於實際到點時間。** 官方系統有預測到點，但沒有公開方法與準確度 [5]。
2. **開放資料很粗。** 車輛動態資料標示每 10 分鐘更新，只有各車的最新位置，沒有歷史軌跡 [2]。
3. **沒有標準答案。** 沒有任何紀錄寫下「垃圾車實際幾點到某個點」，無法直接驗證預測。

### C. Cure（解決方案）

本專題提出 **GarbageGo**，把垃圾車資訊從「查詢車在哪」改成「推薦趕得上的收運點」。系統結合垃圾車 GPS、步行時間與帶有範圍的到點時間（ETA），推薦一個主要收運點和最多 2 個備案。資料不足或車可能已經過了，系統會直接說明，不給沒有依據的精確時間。

**GarbageGo 的優勢：**

| 優勢 | 說明 |
|---|---|
| 直接回答「去哪一點」 | 在我們看過的研究中，還沒有人把「車幾點到」和「走過去要多久」放在一起，判斷現在出發來不來得及 |
| 只用公開資料，方法公開 | 資料全部來自臺中市政府開放資料與 OpenStreetMap；ETA 方法公開，並用 115,742 題測試 |
| ETA 給範圍，也說明可信度 | 每個估計都附範圍與狀態（即時、歷史、過期等）；證據不足時回答「可能已經過了」，不硬猜 |
| 推薦偏保守 | 用「最早可能到點時間」計算餘裕，再留 3 分鐘緩衝：早到等一下的代價小，錯過的代價大 |
| LLM 不編數字 | Claude 只負責聽懂問題、挑工具；時間、地點、步行時間全部來自引擎 |
| 評估嚴謹 | 開發期與測試期分開，每版規則在測試期只跑一次；不偷看未來；有基準方法與 95% 信賴區間 |
| 已經上線 | 公開網頁版與 Android App 都接上同一個後端 |

**與既有研究比較：**

| 研究 | 做了什麼 | 沒做到 | GarbageGo 不同的地方 |
|---|---|---|---|
| 臺中垃圾清運大車隊 [5] | 即時位置、附近收運點、到點前推播 | 有預測到點，但沒公開方法與準確度 | ETA 方法公開，用 115,742 題測試驗證 |
| 新竹垃圾車 ETA [6] | 歷史站間行程分群＋線性迴歸，預測到點 | 使用者自己選點，不算步行 | 車 ETA＋步行一起算，直接推薦去哪一點 |
| 紐約公車 LSTM [7] | 預測公車到站，MAE 約 2.02 分 | 公車情境；只適用訓練過的路線 | 垃圾車情境；ETA 給範圍，不只一個時間 |
| 步行時間與路線 [8][9] | 用路網算步行時間、規劃舒適路線 | 沒有和車輛 ETA 結合 | Valhalla 步行時間＋車 ETA，算出時間餘裕 |
| LLMAP [10] | LLM 只解析需求，路線交給演算法 | 一般行程，不是垃圾清運 | 同樣分工：Claude 只挑工具，數字全來自引擎 |
| 利馬到站通知 [12] | 車接近時推播；知道收運時間的居民由 30% 增至 95% | 單一社區、無對照組；不預測、不算步行 | 比走最近的點多趕上 6.3 個百分點 |
| 收運路線最佳化 [11] | 統合 11 篇研究，平均少 21.51% 收運距離 | 營運端，目標是路線成本 | 居民端：現在出門，趕不趕得上 |

### D. Development（方法）

GarbageGo 採模組化單體架構（FastAPI + PostgreSQL/PostGIS），以 Docker Compose 部署在雲端 VM。核心原則是「**LLM 負責理解，引擎負責計算**」。整體可分成五層：

| 層 | 負責 | GarbageGo 怎麼做 |
|---|---|---|
| L5 互動與輸出 | 把結果給人看 | 網頁與 Android App 的推薦頁、地圖；`/chat` 用中文回答，附查詢依據與站點連結 |
| L4 推理與規劃 | 聽懂問題、挑工具 | Claude（Haiku）；一題最多 3 輪工具呼叫 |
| L3 記憶與狀態 | 記住上下文與車況 | 車況是今天偵測到的到點；對話由網頁帶最近 5 輪，後端不儲存 |
| L2 工具 | 實際計算 | `recommend_stops`、`nearby_stops`、`day_schedule`，背後是 GIS、ETA、推薦引擎與 Valhalla |
| L1 資料與感知 | 取得外部資料 | 開放資料 GPS 與收運點，worker 每 5 分鐘抓一次，存入 PostGIS |

趕不趕得上由 L2 的推薦引擎計算；L4 的 Claude 只決定呼叫哪個工具，再用工具結果回答。

各模組的做法：

1. **到點偵測**：沒有官方到點紀錄，所以從 GPS 軌跡推算。取時段前 60 分鐘到後 90 分鐘的定位點，相鄰兩點連成線段（相隔超過 15 分鐘不連）。線段離收運點 100 公尺內，而且內插出的經過時間落在「時段開始 −30 分鐘」到「時段結束 +45 分鐘」之間，就算一次到點；有多次時，取最接近表定時段的那次。100 公尺是設計時就定下的，沒有拿評估結果回頭調整。開發期偵測到 229,322 筆到點，到點時間比表定開始的中位數只晚 0.9 分鐘（P10 −9.5 分、P90 +14.1 分），垃圾車大多準時。
2. **ETA Engine**：三層估計。第一層是班表（時段中點，範圍為開始 −9 分到結束 +9 分）；第二層是歷史（同一個星期幾、近 8 週、至少 3 筆）；第三層是今天的延誤修正。每個結果都附狀態，共 7 種，例如 `live`、`historical`、`stale`、`passed`。證據不足時回傳 `maybe_passed`（可能已經過了），不硬猜。
3. **GIS Engine**：PostGIS 找附近收運點，Valhalla 依 OpenStreetMap 路網計算步行時間；失敗或超過 5 秒時，改用直線估計並在結果中標示。
4. **Recommendation Engine**：用時間餘裕篩選與排序：

   ```text
   slack = ℓ − (t + w) − b
   ```

   | 符號 | 意義 |
   |---|---|
   | ℓ | ETA 範圍的下緣，也就是垃圾車最早可能到的時間 |
   | t | 查詢（出發）時間 |
   | w | 步行時間 |
   | b | 安全緩衝，固定 180 秒（3 分鐘） |

   slack ≥ 0 才算可行。可行的點依步行時間、資料新鮮度排序，第一名是主推薦，後兩名是備案。每個結果附風險標記（GPS 過期、只有歷史、只有班表、位置約略、直線估計）與推薦理由。都不可行時，系統直接說「沒有點來得及」。

5. **LLM Agent**：Claude 只能透過 3 個工具取得資料。座標在送進模型前就移除，系統提示禁止編造時間與地點；模型無法使用時回傳 HTTP 503，不給編造的答案。

### E. Experiments（評估）

- **資料**：20,090 個收運點（19,479 個有座標），以及 2026-10-05～11-19 的 1,710,839 筆 GPS 紀錄 [2][3]。全部偵測出 345,064 筆到點。
- **切分**：2026-11-07 以前是開發期，所有門檻只用開發期決定。2026-11-07～11-19 是測試期（8 個完整收運日），**只評估一次**，之後不再調整參數。
- **不偷看未來**：每個問題只用提問當下以前的 GPS，重新偵測當天的到點，跟上線系統看到的一樣。
- **ETA 評估**：測試期 115,742 筆到點，各在到點前 10、30、60 分鐘提問。比較班表、歷史、完整三種方法，指標是 MAE、RMSE、落在範圍內的比例，以及錯誤回答「已經過了」的比例。
- **推薦評估**：5,000 筆模擬查詢（seed 42），在收運點周圍 100–400 公尺、時段前 0–60 分鐘提問。比較「走最近的點」與 GarbageGo。95% 信賴區間以「天」為單位 bootstrap 1,000 次。

### F. Findings（成果）

| 項目 | 結果 |
|---|---|
| ETA 誤差（MAE） | 三種方法約 5.0～6.6 分鐘；到點前 10 分鐘：班表 5.15、歷史 5.01、完整 5.29 分鐘 |
| 誤差 10 分鐘內（到點前 10 分鐘） | 85.0%／86.1%／86.3%（班表／歷史／完整） |
| 錯誤說「車已經過了」 | **19.3% → 6.7%**（另有 11.5% 改答「可能已經過了」） |
| 趕上率 | **GarbageGo 99.9%，走最近的點 93.6%，多 6.3 個百分點（95% CI 5.5–7.1）** |
| 代價 | 3% 的查詢不給推薦 |
| 上線檢查（2026-12-20） | 公開網站的推薦（約 2 秒）、ETA、步行路線、AI 問答（約 5 秒）都回傳正確結果 |

**發現：**

1. 校正過的班表估計已經是很強的基準。今天的延誤修正反而最不準，而且提前越久問越差。
2. 對使用者幫助最大的不是更準的分鐘數，而是兩件事：發現車已經走了就改推還來得及的點，以及不確定時誠實說出來。換算下來，走最近的點每 100 次約有 6 次白跑，GarbageGo 約 0.1 次。

**限制：**

- 到點時間是從 GPS 偵測的，不是官方紀錄；約 35% 該收的（收運點, 日期）偵測不到到點，不會出題。
- 測試期只有 8 天，只在臺中一個城市。
- 22.2% 的主推薦當天沒有偵測到到點，結果未知；以全部 5,000 題為分母，確認趕上的是 75.3%，理想上限是 92.6%。
- 排序只看步行時間，沒有考慮等待：等待時間中位數 54.6 分鐘、P90 266.8 分鐘（走最近的點為 49.4 分鐘）。
- 模擬題都在收運點 100–400 公尺內、時段前 0–60 分鐘，對趕上率有利，不代表真實使用。
- **未評估**：真實步行路線（評估用直線 × 1.3）、LLM Agent 的正確率（只做過非正式測試）、真實使用者。

**未來工作：**

- 用機器學習預測 ETA，例如 XGBoost 或分位數迴歸，並分辨「路過」和「真的收運」；目前是統計規則。
- 建立回饋迴圈：存下每次預測與實際到點，資料變化時重新訓練，在測試期比過才換新模型。
- 排序加入「要等多久」。
- 評估真實步行路線、LLM Agent，並做真人使用者研究。

### 中文摘要

臺中市多數家戶垃圾須親手交給短暫停靠的垃圾車，市民錯過時段就得另找收運點。現有 App 提供車輛位置與預計抵達時間，卻沒有回答「現在去哪個點還趕得上」；在我們看過的研究中，也還沒有人把垃圾車到點時間和市民的步行時間放在一起判斷。本研究提出 GarbageGo，只使用政府開放資料與 OpenStreetMap，推薦趕得上的收運點。由於沒有官方到點紀錄，本研究從 GPS 軌跡偵測到點；ETA 引擎疊加班表、歷史與即時延誤三層估計，回傳範圍而非單一時間，證據不足時回答「可能已經過了」而不硬猜；推薦引擎以「最早可能到點時間 − 步行時間 − 3 分鐘緩衝」的時間餘裕排序；LLM Agent 只能透過上述引擎回答自然語言問題，不自行產生時間或地點。在只評估一次的測試期（115,742 筆偵測到點）中，三種 ETA 方法的平均絕對誤差約 5.0～6.6 分鐘，到點前 10 分鐘錯誤回答「已經過了」的比例由 19.3% 降至 6.7%；在 5,000 筆模擬查詢中，推薦收運點的趕上率為 99.9%，高於走最近點的 93.6%（+6.3 個百分點，95% CI 5.5–7.1）。系統已以網頁版與 Android App 公開上線。

**關鍵字**：GIS、Domain AI Agent、ETA Prediction、Feasibility-Based Recommendation、Open Data、Smart Waste Collection

---

## Part 3 — English Abstract（IEEE Style）

> 與論文 `docs/final/paper/main.tex` 的 Abstract **同一份文字**（256 words），改論文時兩邊要一起改。

**GarbageGo: Recommending Reachable Garbage-Truck Stops with GPS-Based ETA and a Tool-Grounded LLM Agent**

**Abstract** — In Taichung, Taiwan, residents must hand their garbage to a truck that stops only briefly at each collection point. Existing apps show where the truck is and when it is expected, but leave residents to work out which stop they can still reach in time; in the studies we reviewed, none combines the truck's arrival time with the walking time of the person who must meet it. We present GarbageGo, which recommends a reachable stop using only public open data: truck GPS, the stop list and OpenStreetMap walking routes. Because there is no ground-truth arrival log, we detect arrivals from GPS by interpolating passes near each stop within its scheduled window. An estimated time of arrival (ETA) engine layers schedule, history and live delay estimates, returns a range rather than a single time, and reports a "maybe passed" status instead of guessing when evidence is weak. A recommendation engine ranks stops by time slack: the earliest likely arrival minus walking time and a 3-minute buffer. A large language model (LLM) agent answers natural-language questions only through these engines. On a held-out test period with 115,742 detected arrivals, mean absolute ETA errors are 5.0 to 6.6 minutes, and wrong "already passed" answers 10 minutes before arrival drop from 19.3% to 6.7%. On 5,000 synthetic queries, the recommended stop is caught in 99.9% of cases with known outcomes, versus 93.6% for the nearest stop, a gain of 6.3 percentage points (95% CI 5.5–7.1). The system is deployed as a public web app with an Android client.

**Index Terms** — Estimated time of arrival (ETA), waste collection, GPS, open data, recommender systems, large language models (LLMs), tool use.

---

## 引用

| 編號 | 來源 |
|---|---|
| [1] | 臺中市政府環境保護局，〈台中「垃圾清運大車隊」服務再升級！APP 動態查詢更直覺　網站同步推動無障礙優化〉，臺中市政府全球資訊網，2026-09-29。<https://www.taichung.gov.tw/8868/8872/9962/3379879> |
| [2] | 臺中市政府環境保護局，「臺中市垃圾清運及資源回收車動態資訊」，政府資料開放平臺，查閱 2026-11-07。<https://data.gov.tw/dataset/83558> |
| [3] | 臺中市政府環境保護局，「臺中市定時定點垃圾收運地點」，政府資料開放平臺，查閱 2026-11-07。<https://data.gov.tw/dataset/84004> |
| [4] | Taichung City Government，「臺中垃圾清運大車隊」，App Store（臺灣），iOS v2.63；評分與評論擷取於 2026-11-07（`docs/research/app-review-snapshot-2026-11-07.md`）。<https://apps.apple.com/tw/app/id935569593> |
| [5] | 臺中市政府環境保護局，「臺中垃圾清運大車隊即時查詢系統網站及 APP」，臺中市政府廉能透明獎申請文件，2021。<https://www.ethics.taichung.gov.tw/media/732603/01_環保局_臺中垃圾清運大車隊即時查詢系統網站及app.pdf> |
| [6] | C.-H. Chen, F.-J. Hwang, and H.-Y. Kung, "Travel Time Prediction System Based on Data Clustering for Waste Collection Vehicles," *IEICE Trans. Inf. & Syst.*, vol. E102.D, no. 7, pp. 1374–1383, 2019. <https://doi.org/10.1587/transinf.2018EDP7299> |
| [7] | S. Rawat *et al.*, "Real-time bus arrival prediction and bus bunching prevention using a multi-agent LSTM approach," *Frontiers in Built Environment*, vol. 12, 2026. <https://doi.org/10.3389/fbuil.2026.1894212> |
| [8] | C. Fink *et al.*, "A travel time matrix data set for the Helsinki region 2023 …," *Scientific Data*, vol. 11, Art. no. 858, 2024. <https://doi.org/10.1038/s41597-024-03689-z> |
| [9] | T. Al Shammas *et al.*, "Development of a GIS-based walking route planner with integrated comfort walkability parameters," *Computers, Environment and Urban Systems*, vol. 103, Art. no. 101981, 2023. <https://doi.org/10.1016/j.compenvurbsys.2023.101981> |
| [10] | L. Yuan *et al.*, "LLMAP: LLM-Assisted Multi-Objective Route Planning with User Preferences," in *Findings of EMNLP 2025*, pp. 7866–7894. <https://doi.org/10.18653/v1/2025.findings-emnlp.416> |
| [11] | R. R. Maciel *et al.*, "The Impact of IoT-Enabled Routing Optimization on Waste Collection Distance: A Systematic Review and Meta-Analysis," *Logistics*, vol. 9, no. 4, Art. no. 161, 2025. <https://doi.org/10.3390/logistics9040161> |
| [12] | N. Duran Guerrero *et al.*, "Improvement of Garbage Collection Management using the Internet of Things," in *Proc. 24th LACCEI*, 2026. <https://doi.org/10.18687/LACCEI2026.1.1.1106> |
