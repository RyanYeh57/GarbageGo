# 期末成果繳交 Todo List

> **建立日期：** 2026-12-15
> **狀態：** 待確認 §0 的 3 件事，再排每天的進度。
> **來源：** 期末繳交 6 項成果清單；現況參考 `DESIGN.md` §實作狀態、`docs/plans/2026-11-25-work-items.md`。

## 0. 要先決定的事

| 編號 | 事情 | 為什麼急 | 結論 |
|---|---|---|---|
| 0-1 | **截止日是哪天** | 時程要從這天倒推 | |
| 0-2 | **DIC3 是什麼格式** | 要知道格式才能寫 #5 | 2026-12-15 使用者提供範例：分 3 個 Part（見 #5）。待老師確認 |
| 0-3 | **Demo site 做哪一種** | 決定 #1 工作量 | ✅ 2026-12-15 選 A。等前端給 App 截圖再做 |

0-3 的兩個選項：

| 選項 | 內容 | 工作量 |
|---|---|---|
| **A. 介紹網頁（建議）** | GitHub Pages 靜態頁：專案介紹、Demo 影片、截圖、連到 repo | 約 1 天 |
| B. 可操作的網站 | 另寫網頁前端，還要一台一直開著的主機 | 多很多 |

## 1. 做事順序

```
#1 系統跑起來 → #2 論文要用的數字 → #4 PPT → #3 影片
                              └→ #5 解析報告（Part 3 跟 #2 共用 Abstract）
#6 隨時可以做，跟其他項目不衝突
```

> ⚠️ #1 卡住的話，#2、#3、#4 都會跟著卡。

## 2. 各項工作

### #1 GitHub + Demo Site 🔴

| 編號 | 工作 | 誰 | 完成 |
|---|---|---|---|
| 1-1 | App 接上真的 API（見 `docs/architecture/app-integration.md`） | | [x] Android 與網頁 App 都接上（PR #30、#31） |
| 1-2 | `/chat` 用真的 API Key 實測一次（目前只有 Mock 測試） | | [x] 2026-12-20 線上版實測，約 5 秒回正確中文 |
| 1-3 | 決定正式部署主機，跑起後端 + Tunnel（`docs/architecture/deploy-host.md`） | | [x] GCP VM + Cloudflare Tunnel（`docs/architecture/deploy-gcp.md`） |
| 1-4 | 匯入最新 GPS 資料（`work-items.md` A3） | | [x] 歷史 1,710,839 筆已匯入；2026-12-11 起 worker 每 5 分鐘收 |
| 1-5 | Demo site（依 0-3 決定的做法） | | [x] 2026-12-20 直接用線上版 https://garbagego.anjyue.com |
| 1-6 | 整理 `README.md`：安裝、執行、Demo 連結 | | [x] 2026-12-20（PR #45） |
| 1-7 | 檢查 repo 沒有 `.env`、Key、憑證 | | [x] 2026-12-21 掃過：只追蹤 `.env.example`（值是空的）；檔案與 git 歷史都沒有 Key 樣式字串 |

### #2 會議論文格式稿 🟡

| 編號 | 工作 | 誰 | 完成 |
|---|---|---|---|
| 2-1 | 確認論文格式（例如 IEEE 雙欄）和頁數限制 | | [x] 2026-12-20 使用者決定 IEEE 雙欄、英文、LaTeX；頁數上限未知 |
| 2-2 | 補推薦評估：趕上率（真的趕得上垃圾車的比例）。設計見 `docs/specs/2026-12-15-recommendation-catch-rate-design.md`；結果見 `docs/research/recommendation-evaluation.md` | | [x] |
| 2-3 | 視時間補 GIS、Agent 評估（目前是 Planned） | | 不做（截止前 2～3 天），論文寫進限制與未來工作 |
| 2-3a | 論文「未來工作」寫機器學習改良 ETA（分位數迴歸、路過 vs 真的收運分類），用 2026-12-11 之後新收的 GPS 當新測試段。2026-12-15 決定期末不做 | | [x] 已寫進論文 §VIII |
| 2-4 | 把 Proposal 6 章改寫成論文：Abstract、Introduction、Related Work、Method、Experiments、Results、Conclusion | | [x] `docs/final/paper/main.tex`（5 頁）；作者欄 2026-12-21 填好（PR #46） |
| 2-5 | 放 ETA 評估結果（`docs/research/eta-evaluation.md`，圖在 `docs/research/img/`） | | [x] 用表格（原圖是中文字，不放） |
| 2-6 | 檢查引用：不虛構來源、不寫沒跑過的結果 | | 引用全取自 `docs/proposal/06-references.md`；[16]、[27] 等條目待逐篇對原文 |

### #3 影片，超過 10 分鐘 🟢（要等 #1）

| 編號 | 工作 | 誰 | 完成 |
|---|---|---|---|
| 3-1 | 寫腳本：動機 → 架構 → 結果 → Demo → 結論 | | [x] `docs/final/video/script.md` |
| 3-2 | 錄 App 操作 Demo | | [x] 2026-12-22 錄線上版（載入與等待有剪短） |
| 3-3 | 配 PPT 講解錄音 | | [x] AI 語音（`edge-tts`），片尾有標示 |
| 3-4 | 剪輯，**要超過 10 分鐘**（`docs/proposal-rule.txt`：>10 min） | | [x] 12 分 14 秒，附字幕；`GarbageGo-final.mp4` 不進 Git |
| 3-5 | 上傳 YouTube、把連結放進 README | | [x] 2026-12-22 上傳（不公開）：<https://youtu.be/27KS925MKRM> |
| 3-6 | 組員把影片完整聽過一遍，確認沒有唸錯 | | [ ] |

### #4 PPT 20 頁 🟢

> 2026-12-19 已做成網頁簡報 `docs/final/slides/index.html`（21 頁，含參考文獻頁）＋ PDF；2026-12-21 對過數字，第 20 頁拿掉已完成的「雲端放收運點資料」。第 2 頁「近八成 5 分鐘以內」以本機 DB 驗證：一般垃圾時段 77.3%（93,717 個）≤ 5 分鐘。

| 編號 | 工作 | 誰 | 完成 |
|---|---|---|---|
| 4-1 | 從 `docs/proposal/GarbageGo.pptx` 延伸 | | [x] 改做網頁簡報，內容沿用期中 |
| 4-2 | 加實作頁：架構、各模組完成狀態 | | [x] 第 7、8 頁 |
| 4-3 | 加結果頁：ETA 圖表、推薦趕上率 | | [x] 第 16、17 頁 |
| 4-4 | 加 Demo 截圖 | | [x] 第 19 頁 |
| 4-5 | 控制在 20 頁 | | [x] 正文 20 頁＋參考文獻 1 頁 |

### #5 專案解析報告（DIC3）+ 資訊圖表 🟢

> 格式依使用者 2026-12-15 提供的範例，分 3 個 Part。範例是 Proposal 階段寫的，期末版要換成實際結果。

| 編號 | 工作 | 誰 | 完成 |
|---|---|---|---|
| 5-1 | **Part 1**：用 NotebookLM 產生「專題解析」PDF（餵論文、`DESIGN.md`、評估結果） | 2026-12-23：NotebookLM 產出的是提案版，Claude 以它為底稿改寫成期末版（`docs/final/dic3/GarbageGo-專題解析.pdf`） | [x] |
| 5-2 | **Part 1**：用 ChatGPT 產生 1 張資訊圖表（Infograph）：問題 → 解法 → 架構 → 成果數字 | 2026-12-23：ChatGPT 的圖混入別的專題，Claude 依原版型重製（`docs/final/dic3/GarbageGo-資訊圖表.png`） | [x] |
| 5-3 | **Part 2**：中文 Abstract，A–F 六段（動機、挑戰、解法、方法、評估、成果）＋中文摘要＋關鍵字 | Claude（2026-12-20 草稿） | [x] |
| 5-4 | **Part 3**：英文 IEEE 格式 Abstract，約 250 字＋Index Terms（跟 #2 論文的 Abstract 共用，不要寫兩份） | Claude（與論文同文，2026-12-20 加長到 256 字，補上優勢） | [x] |
| 5-5 | ⚠️ 把「預期成果」改成**實際跑出來的結果**；還沒評估的部分（例如趕上率）要寫明「未評估」 | 已改；未評估：LLM Agent、真實步行路線、真實使用者 | [x] |
| 5-6 | ⚠️ slack 公式要跟程式一致：程式是 `slack = eta_low − 步行 − 3 分`，沒有 λ、γ 兩項（`DESIGN.md` 實作狀態 Recommendation Engine 那列） | 已改 | [x] |
| 5-7 | 範例裡的外部數字（下載量、準點率 92.61%、API 更新頻率）要附來源再用 | 下載量、更新頻率已附來源；92.61% 找不到可查來源，**已拿掉** | [x] |

### #6 對話開發 Log 匯出 🟢

> 2026-12-21：Claude 共 26 個 session（約 180 MB）；扣掉 9 個自動命名用的小 session，匯出 17 份到 `docs/final/ai-logs/`（約 1.1 MB）。

| 編號 | 工作 | 誰 | 完成 |
|---|---|---|---|
| 6-1 | 確認要交的格式（Markdown／PDF／HTML） | | [x] Markdown（使用者 2026-12-21 決定） |
| 6-2 | 把 session 轉成好讀的格式 | | [x] 每份 session 一個檔，`README.md` 是目錄；只留使用者訊息、Claude 回答、工具呼叫摘要 |
| 6-3 | ⚠️ **刪掉 API Key、Token、精確定位等敏感資料** | | [x] 已遮蔽 Key、Token、密碼、Email、使用者路徑；台灣經緯度只留小數 2 位。匯出後再掃一次，0 筆漏網 |
| 6-4 | 其他組員的 AI 對話紀錄（Codex 等）一起收 | 組員 | [x] 2026-12-23：收錄 RyanYeh57、anjyuelee 兩位，已遮蔽並整理成目錄和摘要；另外兩位不收錄（使用者決定） |

## 3. 收尾檢查

| 編號 | 工作 | 完成 |
|---|---|---|
| 9-1 | `DESIGN.md` 實作狀態更新成最新 | [x] 2026-12-22 改寫成期末版 v1.0 |
| 9-2 | 所有數字都有實跑依據，不寫預期結果當成果 | [ ] |
| 9-3 | Demo 彩排一次（`work-items.md` G3） | [ ] |
| 9-4 | 6 項成果都交出去 | [ ] |
