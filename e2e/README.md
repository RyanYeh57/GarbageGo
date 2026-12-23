# GarbageGo 網頁回歸測試

對應專案根目錄的 `GarbageGo-E2E-Regression-Spec.md`。在本機執行時，瀏覽器仍會開啟 [正式站](https://garbagego.anjyue.com/)，需要網路。測試程式只引用 `web/src/data/models.ts` 的型別，套件與 lockfile 都在 `e2e/`，不用啟動 web 或 backend。

## 本機執行

使用 Node.js 24。在專案根目錄以 PowerShell 執行下列指令。

```powershell
Set-Location e2e
npm.cmd ci
npx.cmd playwright install --only-shell chromium
npm.cmd run check
npm.cmd test
```

依賴與瀏覽器已裝好時，在 `e2e` 直接跑 `npm.cmd test` 即可。終端機會印出 `report/<執行編號>/index.html`。用瀏覽器開啟，點案例標題展開步驟。傳閱離線報告時保留整個編號資料夾，失敗截圖使用相對路徑。測試輸出由 Git 忽略。

## 案例與判讀

| 頁籤 | Live | Mock |
| --- | --- | --- |
| 推薦 | R01 核對當下主站或空結果原因 | R02 週日停收、R03 主站與備案及步行路線 |
| 地圖 | M01 核對底圖圖磚、可見畫布與首站 | M02 乙站詳情、M03 地圖 503 後重新查詢 |
| 問清運 | 無 | C01 回答與步行路線、C02 追問前文、C03 無法使用 AI 時改看推薦 |

- 位置取自 `web/src/test/fixtures.ts` 的 ORIGIN（24.148, 120.674），以瀏覽器模擬定位。部署版提供「使用目前位置」，未見獨立的西區示範選項。M01 會檢查回傳區域內有站點。
- 每案獨立使用 zh-TW、Asia/Taipei 和桌面 Chromium。Live 依當下資料執行。Mock 固定 2026-12-22 17:00，R02 改用 12-20，使用合成站點與替代圖磚。聊天一律攔截，無法據此評估真實 AI。
- 首頁會先查附近站點，M03 的 503 只套用於地圖頁首次查詢。C03 回首頁後點「重新整理」再核對位置，以排除快取影響。
- `npm.cmd test -- --list` 只列案例。單案除錯可用 `npm.cmd test -- -g R03 --reporter=list`。整套報告要求 9 個不同 ID 全通過，略過、漏跑、逾時或寫檔失敗都會使整套驗收失敗。
- 本機報告的 SHA 是目前 HEAD，未提交的測試內容不包含在該 SHA。部署版本需另查部署紀錄。

## GitHub Actions

`.github/workflows/regression.yml` 僅設手動觸發。待使用者允許並將 workflow 納入預設分支後，可從 Actions → GarbageGo 網頁回歸測試 → Run workflow 執行。每次保存 14 天，下載並解壓縮 Artifact 後開啟 index.html。請同時確認工作成功與 Artifact 可用。取消或 runner 異常中止可能沒有報告。

## 線上報告

在 Actions 的 regression summary 展開九案，發布成功後從 publish summary 點選「查看本次完整 HTML 測試報告」。管理員須在 Settings → Pages → Build and deployment 將 Source 設為 GitHub Actions，並允許 github-pages 環境部署測試分支。未開通時仍可使用摘要及 Artifact。

成功與失敗報告會保存在 gh-pages 的 e2e/<run_id>/<run_attempt>/。報告及測試截圖可能公開，僅使用合成定位與測試問題。分支持續保留歷史紀錄，與 Artifact 的 14 天期限分開。本機 act 不執行發布。
