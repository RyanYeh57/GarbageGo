# 網頁版設計（React + Vite）

> **建立日期：** 2026-12-17
> **狀態：** Implemented / Unverified（方向已由使用者確認，驗證結果見 §8）
> **範圍：** `web/`、`docker-compose.yml` 的 `web` 服務。後端程式沒有改
> **依據：** Figma「GarbageGo｜臺中垃圾清運・Android App」（21 個畫面，390px 寬）、`docs/architecture/app-integration.md`、`docs/architecture/api-reference.md`
> **改變的決定：** `p1-tech-selection.md` D3 原本寫不做網頁；使用者 2026-12-17 決定加做，並部署到 GCP

## 1. 目標與不做的事

| 做 | 不做 |
|---|---|
| 和 Android App 相同的功能，接同一組 7 支 API | 登入、推播、離線使用 |
| 手機寬度照 Figma；電腦有自己的版面 | 儲存使用者位置或對話紀錄 |
| 部署到現有的 GCP VM | 在網頁端自己算 ETA、推薦或步行時間 |

## 2. 技術

| 項目 | 選擇 | 沒選的 |
|---|---|---|
| 框架 | React 19 + TypeScript + Vite 8 | Next.js：多一個伺服器要維護，用不到。Compose Multiplatform：要大改 Android 版 |
| 路由 | React Router | — |
| 地圖 | MapLibre GL JS + 國土測繪中心 EMAP（最高 15 級） | — |
| 樣式 | 一個 CSS 檔，變數名稱和 Figma 相同 | CSS 框架 |
| 字型 | Noto Sans TC、Space Grotesk、Barlow Condensed，跟網頁一起放，不連 Google | — |
| 測試 | Vitest + Testing Library | — |

瀏覽器需求：2024 年以後的 Chrome、Edge、Firefox、Safari 17.4 以上。

## 3. 架構

```text
web/src/
  core/mvi.ts   createStore：send(intent) → reduce（純函式）→ state；run 負責呼叫 API
  data/         api（逾時、錯誤轉換）、session（出發位置、推薦、附近站）、location
  domain/       不依賴瀏覽器的純邏輯：ETA 怎麼顯示、每週班表、地址與時間格式
  ui/           元件、CSS、地圖、stage（電腦版右邊的地圖）
  feature/      home、nearby、stop、walk、origin、chat、info、settings
```

- 沿用 MVI：畫面只送 `Intent`、只讀 `State`。導頁直接用連結，可以另開分頁、可以按瀏覽器上一頁。
- 首頁和問答的 store 放在整個網頁共用的 `AppContainer`，切到別頁再回來不會重查，也不會重花 AI 費用。

### 3.1 版面

| 寬度 | 版面 |
|---|---|
| 960px 以下 | 照 Figma：單欄、底部導覽；內容最寬 600px |
| 960px 以上 | 左側導覽列 92px、內容 420px、其餘是固定的地圖。換頁時地圖留著，只換標記 |

電腦版面不在 Figma 裡，是照 Material 的 navigation rail 做法設計的。

### 3.2 連後端

瀏覽器只打同網域的 `/api/*`，由代理去掉 `/api` 再轉給後端，所以後端不用開 CORS：

- 開發：Vite 轉到 `web/.env.local` 的 `API_TARGET`（不進 Git），沒設定就用 `http://localhost:8000`。
- 正式：`web/Caddyfile` 轉到 Compose 網路裡的 `api:8000`。

公開網址不寫進 repo。

## 4. ETA 顯示

和 Android 版相同：`live`、`historical` 顯示推估範圍；`schedule_only`、沒有歷史的 `stale` 只顯示表定時段並寫「表定」；`passed` 和**不認得的值**都當成已經過；`no_data` 不顯示時間。時間一律換成臺北時間，不看使用者電腦的時區。實作在 `web/src/domain/eta.ts`。

## 5. 和 Android 版、設計稿不同的地方

| # | 差異 | 原因 |
|---|---|---|
| 1 | 沒有改後端網址的設定頁；設定頁只剩模擬時間和連線測試，而且只有開發版有 | 網頁和 API 同網域，沒有網址要填 |
| 2 | 下拉重新整理改成「重新整理」按鈕 | 下拉在瀏覽器是重新載入整頁 |
| 3 | 授權按鈕寫「允許使用位置」；被拒絕時留在原頁說明怎麼打開 | 瀏覽器記住拒絕後不會再跳出詢問，直接跳到選點會讓人不知道發生什麼事 |
| 4 | 地圖有放大、縮小按鈕 | 電腦沒有雙指縮放 |
| 5 | 按 Enter 送出問題，Shift+Enter 換行；注音選字中的 Enter 不會送出 | 鍵盤操作 |
| 6 | ~~重新整理網頁後要重選出發位置~~ 2026-12-19 改：重新整理後還記得出發位置，關掉分頁才清掉 | 見 §6 隱私 |
| 7 | 還沒選出發位置就點「問清運」，先跳去選位置，選好回到問清運（不是推薦首頁）；在選位置頁按返回回到上一頁，不會一直被彈回去 | 沒有位置問不了，送出問題才跳會讓人白打字（2026-12-19 加） |
| 8 | AI 回答有推薦站點時，回答頁直接放「查看步行路線」（主要按鈕），「查看站點與時間」改成次要；沒推薦站點（只列附近點、查班表）就都不放 | 推薦本來就算了步行時間，原本要先進站點頁才看得到路線，多點一層（2026-12-19 加） |

## 6. 錯誤、隱私

- 逾時照 `app-integration.md` §5.2：一般 10 秒、路線 15 秒、推薦 20 秒、對話 60 秒。任何 API 都不自動重試。
- 502、504、52x 是代理或 Cloudflare 連不到後端，顯示「暫時查不到收運資訊」。
- Caddy 不開 access log：API 網址裡有使用者的座標。
- 出發位置存在**這個分頁的 sessionStorage**（key `garbagego.origin`，只存 `{lat, lon}`）：重新整理還在，關掉分頁就由瀏覽器清掉，不送到伺服器存。瀏覽器擋掉儲存時退回只放記憶體。用途、保存方式、保留期限由使用者 2026-12-19 確認（AGENTS.md §9.4）；選位置頁的說明改成「位置只存在這個瀏覽器分頁，關掉分頁就清除，不會存到伺服器。」不用 localStorage：那會一直留著，要另訂保留期限和清除按鈕。
- 用 `http` 開會轉到 `https`（看 Cloudflare 帶來的 `X-Forwarded-Proto`）：`http` 下瀏覽器會擋定位，座標也會用明文傳。
- 頁面加 `noindex`：後端沒有登入驗證，先不讓搜尋引擎收錄。

## 7. 部署（GCP VM）

`web` 是獨立容器（Caddy，約 30 MB），放在 `web` profile，平常 `docker compose up -d` 不會建。只綁 VM 的 `127.0.0.1:8088`，對外要走 Cloudflare Tunnel。

VM 只有 2 GB 記憶體、沒有 swap，**不要在 VM 上打包**。在自己電腦建好再送上去：

```bash
docker build --platform linux/amd64 -t garbagego-web ./web
docker save garbagego-web | gzip > garbagego-web.tar.gz
gcloud compute scp garbagego-web.tar.gz garbagego-vm:/tmp/ --project=<PROJECT_ID> --zone=asia-east1-b --tunnel-through-iap
```

在 VM 的 `/opt/garbagego`：

```bash
gunzip -c /tmp/garbagego-web.tar.gz | sudo docker load
sudo docker compose --profile web up -d --no-deps web   # 不會動到 api、db、worker
curl http://127.0.0.1:8088/api/health
```

**對外網址（2026-12-17 已設定）：** Cloudflare 後台 → Networking → Tunnels → 現有的 tunnel → Add route → Published application，子網域自選，Service URL 填 **`http://web:80`**。DNS 會自動建立。網址不寫在 repo，問帳號擁有者。

> 這個分支進 `main` 之前，VM 的 `web` 服務寫在 `/opt/garbagego/docker-compose.override.yml`。`git pull` 帶進 `docker-compose.yml` 的 `web` 之後，把 override 裡那一段刪掉。

公開之後，拿到網址的人都能用 `/chat`（會花 Claude API 費用；後端限制全站每分鐘 10 次）。

## 8. 驗收與驗證結果（2026-12-17）

| 驗收條件 | 結果 |
|---|---|
| `npm test`、`npm run build` 通過 | 通過：65 個測試（假 API，不是真的 API 測試），型別檢查 0 錯誤 |
| 7 種 ETA 狀態和不認得的值都能顯示 | 通過：單元測試＋瀏覽器用假資料逐一看過 |
| 404、429、503、502、定位被拒絕都有對應畫面 | 通過：瀏覽器用假資料看過；逾時、422、非 JSON 只有單元測試 |
| 主要流程用真資料走過 | 通過：無頭 Chrome，390px 和 1440px，本機後端＋真資料（模擬 2026-11-17 18:49；容器版另用當下的即時 GPS） |
| 部署到 GCP，外面打得開 | 通過：經 Cloudflare 的公開網址，用 curl 和無頭 Chrome（390px、1440px）測過首頁、地圖、`/stops/nearby`、`/recommendations`，`http` 會轉到 `https` |

還沒驗證：

- 正式資料庫沒有收運點，所以 GCP 上只看得到「2 公里內沒有收運點」，有推薦結果的流程沒在正式環境測過。
- 網頁版還沒看過真的 AI 回答（只測過假資料和錯誤畫面）。
- 只在 Chrome 測過；Safari、Firefox、實體手機都還沒測。
