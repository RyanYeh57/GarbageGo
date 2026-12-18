# Android App 設計（MVI + Jetpack Compose）

> **建立日期：** 2026-12-16
> **狀態：** Implemented / Unverified（2026-12-16；方向已由使用者確認，驗證結果見 §9）
> **範圍：** `android/`，接上 7 支後端 API，畫面依 Figma「GarbageGo｜臺中垃圾清運・Android App」
> **依據：** Figma `55MWJD90zqy87fFpQSonPQ`（21 個畫面）、`docs/architecture/app-integration.md`、`docs/architecture/api-reference.md`、線上 `/openapi.json`
> **取代：** `p1-tech-selection.md` D3 的 MVVM。使用者 2026-12-16 決定改用 MVI。

## 1. 目標與不做的事

| 做 | 不做 |
|---|---|
| Figma 的 21 個畫面，接真的 API | 登入、推播、背景定位 |
| 7 種 ETA `status` 都能顯示，不認得的值不閃退 | 在 App 端自己算 ETA、推薦或步行時間 |
| 後端網址可以在 App 內改 | 儲存使用者位置或對話紀錄 |
| 手動選點，不給定位權限也能用 | 離線地圖 |

## 2. 架構

單一 Gradle module，依功能分資料夾。

```text
android/app/src/main/kotlin/com/garbagego/app/
  core/       MviViewModel
  data/       api（Retrofit、DTO、錯誤轉換）、GarbageGoRepository、SettingsStore、SessionStore、LocationProvider
  domain/     不依賴 Android 的純邏輯：ETA 怎麼顯示、每週班表分組、地址與時間格式
  ui/         theme（Figma tokens）、components、map
  feature/    home、nearby、walk、stop、datainfo、origin、settings、chat
  navigation/ 路由
```

### 2.1 MVI

```text
Screen --Intent--> ViewModel.onIntent() --reduce--> StateFlow<UiState> --> Screen
                          └--Effect（一次性：導頁、要求權限）--> Route
```

- 每個畫面一組 `UiState`（immutable）、`Intent`（sealed interface）、`Effect`（需要時才有）。
- `XxxRoute` 拿 ViewModel、收 Effect；`XxxScreen(state, onIntent)` 不知道 ViewModel 存在，可以單獨預覽和測試。
- 依賴用 `AppContainer` 手動注入，不用 Hilt。

### 2.2 技術

| 項目 | 選擇 |
|---|---|
| minSdk / targetSdk / compileSdk | 26 / 36 / 37.2（compileSdk 是 `maplibre-compose` 0.21.0 要求） |
| 網路 | Retrofit 3 + OkHttp 5 + kotlinx.serialization |
| 導頁 | Navigation Compose（type-safe routes） |
| 設定 | DataStore Preferences |
| 地圖 | `maplibre-compose` 0.21.0（0.x 版，版本鎖死）+ 國土測繪中心 EMAP；引擎用 OpenGL 版（minSdk 26 的舊機不一定有 Vulkan） |
| 定位 | `LocationManagerCompat`，不加 Play Services |
| 字型 | Noto Sans TC、Space Grotesk、Barlow Condensed（都是 OFL，放進 App） |

## 3. 畫面與 API

| Figma | 畫面 | API |
|---|---|---|
| 01、10、20 | 推薦（有推薦／沒有合適／連線失敗） | `POST /recommendations` ＋ `GET /stops/nearby` |
| 02 | 附近地圖與清單 | `GET /stops/nearby` |
| 03、06、21 | 步行路線（推薦／備選／粗估） | `GET /stops/{id}`、`/stops/{id}/eta`、`/routes/walk` |
| 04、05、07、09 | 收運點詳情（依 ETA 狀態變化） | `GET /stops/{id}`、`/stops/{id}/eta` |
| 08 | 資料說明 | 無 |
| 11、12、13 | 出發位置、定位授權、地圖選點 | 選點時 `GET /stops/nearby` 查區名 |
| 14、15 | 連線設定、已套用 | `GET /health` |
| 16～19 | 清運問答、草稿、回答 | `POST /chat` |

`/stops/nearby` 用 `radius=2000` 打一次：第一筆當頁首區名，500 公尺內的當「附近 N 站」和地圖清單。

## 4. ETA 顯示

| `status` | 標籤 | 卡片時間 |
|---|---|---|
| `live` | GPS 估計 | `eta_low`～`eta_high`，附車輛回報時間 |
| `historical` | 歷史推估 | `eta_low`～`eta_high` |
| `stale` | GPS 已過期 | `method = historical_avg` 用推估範圍；否則用表定時段 |
| `schedule_only` | 僅有表定 | 表定時段 |
| `maybe_passed` | 可能已過 | 有 `eta` 時用推估範圍，否則用表定時段 |
| `passed`、不認得的值 | 已經過 | 表定時段 |
| `no_data` | 今天不收 | 不顯示時間 |

- 表定時段一定寫「表定」，不寫成抵達時間。
- 開始等於結束時只顯示一個時刻。

## 5. 設計稿和 API 對不上的地方

| # | 設計稿 | 問題 | 做法 |
|---|---|---|---|
| 1 | 「示範資料」「原型使用固定示範位置」等字樣 | 原型註解，不是產品文案 | 移除或換成真實說明；只有設定了模擬時間才標「模擬時間」 |
| 2 | 清單每站顯示 ETA 狀態和步行時間 | `/stops/nearby` 沒有這些欄位 | 推薦過的站顯示步行時間；其他站顯示今天的表定時段和直線距離 |
| 3 | 範例問題「示範路 1 號哪些天收資源回收？」 | `/chat` 的工具查不到每週班表 | 改成「附近今天哪些站收資源回收？」 |
| 4 | 回答有標題「先去示範路 1 號」 | `/chat` 只回 `reply` | 有主推薦時用 `tool_results` 組出標題，否則不顯示標題 |
| 5 | 沒有 `maybe_passed`、`passed`、`no_data` 的畫面 | 設計稿較早 | 用同一組卡片和提示元件補上 |
| 6 | 歷史推估、GPS 過期的詳情頁沒有步行按鈕 | 後端仍會推薦這些站 | 主按鈕照設計稿，另外加次要按鈕「查看步行路線」 |
| 7 | 歷史推估的詳情頁沒有每週班表 | 步行頁的按鈕寫「查看站點與每週時段」 | 補上每週班表 |
| 8 | 地圖是示意圖 | 要接真地圖 | EMAP 圖磚，左下圖例改成出處標示 |
| 9 | 每週時段假設每天同一時間 | 真資料每天可能不同 | 全週同一時段照設計稿；不同時把時間寫在每一列 |
| 10 | 粗估時不畫路線 | `app-integration.md` §4.5 寫可以畫直線 | 照設計稿不畫，標「直線粗估」 |
| 11 | 沒有畫重新整理 | 車輛位置一直在變 | 可以下拉重新整理；回到前景時資料超過 60 秒就重查，並顯示「HH:mm 查詢」 |
| 12 | 推薦卡沒有風險標籤 | `app-integration.md` §4.5 要求標示 | 加「位置是大概的」「步行時間是粗估」標籤 |
| 13 | 詳情頁沒有車號 | API 有 `car_licence` | 在班表下方顯示清運車號 |
| 14 | 設定按鈕只寫套用 | 填錯網址要馬上知道 | 改成「套用並測試」，顯示 `/health` 結果 |
| 15 | AI 回答一定有依據 | `tool_results` 可能是空的 | 沒有依據時提醒「請以班表和推薦結果為準」；草稿頁提醒不要輸入個人資料 |
| 16 | 地圖上每站都標站號（只畫了 3 站） | 市區一次有 50 站，站號會疊在一起 | 只有推薦和備選標站號，其他站用小圓點，一樣可以點（使用者 2026-12-16 確認） |
| 17 | 備選區標題「晚一點的選擇」 | 後端的備選可能比首選更早到 | 改成「其他選擇」（使用者 2026-12-16 確認） |

## 6. 錯誤、逾時與隱私

- 逾時照 `app-integration.md` §5.2：一般 10 秒、路線 15 秒、推薦 20 秒、對話 60 秒。
- 一般 API 允許 OkHttp 重送一次斷掉的閒置連線；`/chat` 會花費用，用獨立的連線設定，不重送。
- `/chat` 不自動重試；只要不是 200 就顯示「AI 助理暫時不能用」和「改看推薦站點」，429 另外提示稍後再試。
- 出發位置只放記憶體，App 關掉就沒了；不寫 log、不存檔。
- 關閉 `allowBackup`。`http` 只有 debug 版能用，而且只限本機位址；release 版只接受 `https`。

## 7. 後端網址與模擬時間

- 預設網址來自 `android/local.properties` 的 `garbagego.baseUrl`（不進 Git），沒寫就用 `http://10.0.2.2:8000`。公開網址不寫進 repo（`deploy-gcp.md` §5）。
- 設定頁可以改網址，套用後馬上打 `/health` 確認。
- 模擬時間（API 的 `at`）只有 debug 版的設定頁看得到。

## 8. 驗收條件

1. `./gradlew testDebugUnitTest lintDebug assembleDebug` 通過。
2. 7 種 ETA 狀態和不認得的值都有測試，不閃退。
3. 422、404、429、503、非 JSON 的 500、逾時、連不到都轉成對應畫面。
4. 主要畫面在模擬器和 Figma 並排比對，結構一致。
5. 對線上 API 實測：`/health`、`/stops/nearby`、`/recommendations`、`/routes/walk`、`/chat` 錯誤處理。

## 9. 驗證結果（2026-12-16）

| 驗收條件 | 結果 |
|---|---|
| 1 | 通過：81 個單元測試、lint 0 錯誤、debug APK 編譯成功 |
| 2 | 通過：單元測試＋模擬器逐一看過，沒有閃退 |
| 3 | 單元測試通過；模擬器上另外看過連不到、500、503、429 |
| 4 | 通過：21 個畫面都和 Figma 並排比對過，結構一致；刻意的差異列在 §5 |
| 5 | **部分通過**：App 連線上 API 驗證了 `/health`、空清單、沒有推薦、`/chat` 503。`/routes/walk` 只用指令確認有回應。有資料的流程改用本機後端驗證（見下） |

**本機後端＋真資料**（`garbagego-devdata-v1`：20,090 個收運點、2026-11-17 整天 GPS；模擬時間 11/17 18:00 和 18:49）：推薦、附近地圖、真的 Valhalla 步行路線、詳情、每週班表（含同一天兩種時段）、`live` 和 `stale` 都正常。只有 1 天的到點紀錄，所以 `historical` 還沒用真資料看過。

真資料發現的問題：

- 市區站點很密：西區 500 公尺內有 142 站，API 只回最近 50 個。原本寫「附近 50 個」不正確，已改成「最近 50 個收運點／只列出最近的站」。
- 市區地圖上 50 個站號標記會互相重疊，已改成只標推薦和備選（§5 第 16 項）。

**Android 17 模擬器**：targetSdk 37 的 App 預設不能連區域網路，所以連不到 `10.0.2.2` 的本機後端。targetSdk 改成 36 後正常，並用真資料走過推薦、步行、詳情、地圖和問答。以後要升到 37，開發版需要另外宣告並要求 `ACCESS_LOCAL_NETWORK`；只連公開 `https` 網址則不受影響。

還沒驗證：

- 線上 `/stops/nearby` 回 0 筆，所以有推薦結果的流程還沒用**線上**後端測過。
- `/chat` 原本回 503；2026-12-16 後端設定 Key 後，在 App 問了 1 題，3.2 秒收到真的回答，「回答依據」也正常顯示。但線上沒有收運點，AI 把「查無資料」說成「今天都沒有收」，有資料時的回答品質還沒測過。
- 還沒在實體手機測；release 版還沒編譯和簽章。

Android 8 模擬器抓到一個單元測試測不到的問題：正則的 `\p{IsHan}` 在 Android 8 會讓 App 一開就閃退，已改成直接寫漢字範圍。單元測試跑在電腦的 JVM 上，改到正則時要另外在舊版 Android 確認。
