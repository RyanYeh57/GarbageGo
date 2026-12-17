# Android App 實作計畫

> **規格：** `docs/specs/2026-12-16-android-app-design.md`
> **分支：** `feat/android-app`
> **跑測試：** 在 `android/` 下 `./gradlew testDebugUnitTest`

| # | 工作 | 驗證 | 完成 |
|---|---|---|---|
| 1 | 專案骨架、版本目錄、字型、圖示、插圖 | `./gradlew assembleDebug` | [x] |
| 2 | `domain/`：ETA 顯示、每週班表、地址與時間格式（先寫測試） | 單元測試 | [x] |
| 3 | `data/`：DTO 寬鬆解析、錯誤轉換、Repository（先寫測試，MockWebServer） | 單元測試 | [x] |
| 4 | 8 個 ViewModel（先寫測試） | 單元測試 | [x] |
| 5 | Theme、共用元件、地圖 | 編譯 | [x] |
| 6 | 各畫面與導頁 | 模擬器 | [x] |
| 7 | 和 Figma 並排比對、修正 | 截圖 | [x] |
| 8 | 對線上 API 實測 | 模擬器 | 部分：線上沒有收運點資料；有資料的流程已用本機後端＋真資料補測；`/chat` 設定 Key 後問過 1 題 |
| 9 | 同步 `DESIGN.md`、`README.md`、架構文件 | 檢查內容一致 | [x] |
