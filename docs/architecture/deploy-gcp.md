# GCP 部署手冊（單台 VM + Docker Compose）

> 對應：`docs/architecture/deploy-host.md`（自備主機版）、`docs/docker-guide.md`。
> 狀態：**Implemented / Verified（部分）**：VM 上 `db`、`api`、`worker` 已實測（§6）；對外 `https` 網址（Cloudflare 帳號 tunnel）已放真的 token，從一台電腦測通 `/health`，VM 重開機後會自己恢復（§6），手機行動網路還沒測；開發資料尚未還原。2026-12-20 從外部打公開網址 `https://garbagego.anjyue.com`：收運點、推薦、ETA、步行、AI 問答都正常，代表資料與 `ANTHROPIC_API_KEY` 已在正式環境（還原步驟由管主機的人處理，本文件沒記錄）。
> 最後更新：2026-12-16

**白話：** 把 `deploy-host.md` 那台「不關機的電腦」換成一台 GCP VM，跑的還是同一份 `docker-compose.yml`，程式不用改。

---

## 1. 架構

| 項目 | 設定 |
|---|---|
| 機器 | Compute Engine `e2-small`（2 GB RAM），`asia-east1-b`（彰化） |
| 系統 | Debian 12，開機磁碟 30 GB `pd-balanced` |
| 服務 | `docker compose up -d --build`：`db`、`api`、`worker`（都是 `restart: unless-stopped`） |
| 程式位置 | VM 上的 `/opt/garbagego`（`git clone` 的 `main`） |
| `.env` | 第一次開機時在 VM 上產生（隨機資料庫密碼，權限 `600`、擁有者 `root`），**不在 repo、也不在本機** |
| 對外 | **沒有開任何入站的埠**。`api` 只綁 VM 的 `127.0.0.1:8000`；要公開就用 Cloudflare Tunnel（VM 主動連出去） |
| SSH | 只能走 IAP：防火牆 `default-allow-ssh` 只允許 `35.235.240.0/20`，`default-allow-rdp` 已刪除 |
| VM 權限 | 沒有掛 service account（VM 不需要呼叫 GCP API） |

VM 需要往外連：Docker Hub、GitHub、臺中市 83558 GPS API、Valhalla 公開伺服器、Claude API、Cloudflare。所以保留了一個臨時外部 IP（重開機可能會換，沒有東西依賴它）。

---

## 2. 第一次建立

`<PROJECT_ID>` 換成你的 GCP 專案（要先開帳單、啟用 Compute Engine API）。

```bash
gcloud compute firewall-rules delete default-allow-rdp --project=<PROJECT_ID> -q
gcloud compute firewall-rules update default-allow-ssh --project=<PROJECT_ID> \
  --source-ranges=35.235.240.0/20

gcloud compute instances create garbagego-vm --project=<PROJECT_ID> \
  --zone=asia-east1-b --machine-type=e2-small \
  --image-family=debian-12 --image-project=debian-cloud \
  --boot-disk-size=30GB --boot-disk-type=pd-balanced \
  --no-service-account --no-scopes \
  --metadata=enable-oslogin=TRUE \
  --metadata-from-file=startup-script=scripts/deploy/gcp-startup.sh
```

`scripts/deploy/gcp-startup.sh` 第一次開機會：裝 Docker → `git clone` → 產生 `.env` → `docker compose up -d --build`。約 3.5 分鐘。之後每次開機都會再跑一次，但已經做過的步驟會跳過。

看進度（不用 SSH）：

```bash
gcloud compute instances get-serial-port-output garbagego-vm \
  --project=<PROJECT_ID> --zone=asia-east1-b | grep "garbagego startup done"
```

---

## 3. 日常操作

進 VM：

```bash
gcloud compute ssh garbagego-vm --project=<PROJECT_ID> --zone=asia-east1-b --tunnel-through-iap
cd /opt/garbagego
```

| 要做什麼 | 在 VM 上跑 |
|---|---|
| 健康檢查 | `curl http://127.0.0.1:8000/health` |
| 看狀態 | `sudo docker compose ps` |
| 看 GPS 有沒有在收 | `sudo docker compose logs worker --tail 5` |
| 更新程式 | `sudo git pull && sudo docker compose up -d --build` |
| 填 Claude API Key（`/chat` 用） | `sudo nano .env` 填 `ANTHROPIC_API_KEY`，再 `sudo docker compose up -d` |

從自己電腦直接打 VM 上的 API（不公開網址）：

```bash
gcloud compute ssh garbagego-vm --project=<PROJECT_ID> --zone=asia-east1-b \
  --tunnel-through-iap -- -N -L 8000:127.0.0.1:8000
# 另開一個終端機：curl http://127.0.0.1:8000/health
```

停機省錢（磁碟仍會計費，資料留著）：`gcloud compute instances stop garbagego-vm ...`；再開用 `start`。

---

## 4. 對外 `https` 網址（Cloudflare 帳號 tunnel）

用 Cloudflare 帳號建的 tunnel，網址固定（要有一個放在 Cloudflare 的網域）。和免帳號的 Quick Tunnel（`--profile tunnel`，見 `deploy-host.md` §2）是兩個不同的服務，互不影響。

**在 Cloudflare 後台（帳號擁有者做）：**

1. Zero Trust → Networks → Tunnels → 建一個 tunnel，類型選 **Cloudflared**。
2. 安裝畫面會顯示一串 token（`eyJ...`），先複製。**token 等於這條 tunnel 的鑰匙，不要貼到群組、對話或 commit。**
3. Public Hostname：選子網域與網域；Service 類型選 **HTTP**，URL 填 **`api:8000`**（`tunnel-named` 容器和 `api` 在同一個 Docker 網路，所以用服務名稱，不是 `localhost`）。

**把 token 放進 VM（在自己電腦的終端機跑，會問 token，貼上時畫面不會顯示）：**

```bash
gcloud compute ssh garbagego-vm --project=<PROJECT_ID> --zone=asia-east1-b \
  --tunnel-through-iap -- -t sudo garbagego-set-tunnel-token
```

這個小工具（VM 上的 `/usr/local/bin/garbagego-set-tunnel-token`，來源是 `scripts/deploy/set-tunnel-token.sh`，新 VM 要自己用 `sudo install -m 755` 放上去）會把 `TUNNEL_TOKEN` 寫進 `/opt/garbagego/.env`，再只重開 `tunnel-named`（`--no-deps`，不動 `db`、`api`）。

**成功：** 印出幾行 `Registered tunnel connection`。印出 `Provided Tunnel token is not valid` 就是 token 貼錯，重跑同一行。

| 要做什麼 | 在 VM 的 `/opt/garbagego` 跑 |
|---|---|
| 看 tunnel 狀態 | `sudo docker compose --profile tunnel-named logs tunnel-named --tail 20` |
| 關掉公開網址（後端照跑） | `sudo docker compose --profile tunnel-named stop tunnel-named` |
| 再打開 | `sudo docker compose --profile tunnel-named up -d --no-deps tunnel-named` |

> ⚠️ `main` 還沒有 `tunnel-named` 服務時，VM 上靠 `/opt/garbagego/docker-compose.override.yml` 補上同一段設定。等 `docker-compose.yml` 的修改進 `main`、VM `git pull` 之後，把這個 override 檔刪掉。

---

## 5. 還沒做的

| 項目 | 狀態 | 說明 |
|---|---|---|
| 對外 `https` 網址 | Implemented / Verified（部分） | 真的 token 已放上 VM，tunnel 連上，從一台電腦測通，VM 重開機後約 34 秒自己恢復（§6）。還沒測：手機行動網路。網址不寫在 repo（API 沒有驗證），要用的人問帳號擁有者 |
| 還原開發資料 | Planned | `scripts/db/restore-devdb.ps1` 是 PowerShell，VM 上要用等效的 `pg_restore` 指令。沒還原前 `/stops/nearby` 回 `[]` |
| `ANTHROPIC_API_KEY` | Planned | 沒填時 `/chat` 回 503 `chat_unavailable` |
| 備份 | Planned | 目前沒有排程備份；VM 磁碟壞掉資料就沒了 |
| API 驗證 | — | 7 支 API 都沒有登入驗證；網址公開後，拿到的人都能呼叫 |

---

## 6. 測試紀錄

| 日期 | 測什麼 | 結果 |
|---|---|---|
| 2026-12-16 | 開機腳本從空 VM 跑到 `docker compose up` 完成 | ✅ 約 3.5 分鐘（VM 建立 10:36:57 UTC → 腳本完成 10:40:15 UTC），commit `73fe9d5` |
| 2026-12-16 | VM 內 `curl /health` | ✅ `{"status":"ok","db":"ok",...}` |
| 2026-12-16 | VM 內 `GET /routes/walk` | ✅ 200，`method: valhalla`（VM 連得到 Valhalla 公開伺服器） |
| 2026-12-16 | VM 內 `GET /stops/nearby`、`POST /recommendations` | ✅ 200，但資料庫沒有收運點，回空結果 |
| 2026-12-16 | `worker` 抓 GPS | ✅ 第 2 輪起每輪 `fetched=662`。⚠️ 第 1 輪 `ProgrammingError`：`worker` 比 `api` 的 migration 早跑，資料表還沒建好；下一輪自己恢復 |
| 2026-12-16 | VM 重開機（`instances reset`）後不手動操作 | ✅ 49 秒內 `/health` 恢復，資料還在 |
| 2026-12-16 | `tunnel-named` 接線（假 token） | ✅ token 有傳進容器，Cloudflare 回 `Provided Tunnel token is not valid`；`--no-deps` 後 `db`、`api`、`worker` 沒被重開。⚠️ 第一版小工具沒加 `--no-deps`，`db`、`api` 被重建一次（約 8 秒），已修正。測完已移除假 token 和容器 |
| 2026-12-16 | `tunnel-named` 真的 token ＋ 對外網址 | ✅ 4 條 `Registered tunnel connection`（`tpe03`、`hkg09`、`hkg01`），Cloudflare 後台顯示 Healthy；從自己電腦打對外 `https` 網址的 `/health` 回 200（0.76 秒），`/docs` 200。`db`、`api`、`worker` 沒被重開。token 是用管線餵給小工具，不是手動貼 |
| 2026-12-16 | VM 重開機（`instances reset`）後對外網址不手動操作 | ✅ 測兩次。第 2 次（乾淨的）：送出 reset 後 34 秒，對外 `/health` 回 `db: ok`，之後連續 15 次都正常；4 個容器都沒被重建。⚠️ 第 1 次：tunnel 20 秒就連回來，但開機腳本的 `docker compose up` 把 `db`、`api`、`worker` 重建了一次，對外先回 `db: error`、再回幾秒 502，48 秒才正常。原因：這三個服務用 `env_file: .env`，`.env` 多了 `TUNNEL_TOKEN` 就算設定有變。只會發生在改過 `.env` 後的第一次 `up`。副作用：`TUNNEL_TOKEN` 也進了這三個容器的環境變數（它們用不到） |
| 2026-12-16 | 入站的埠 | ✅ `8000`、`5432` 只綁 `127.0.0.1`；對外只有 `22`，且防火牆只放行 IAP |

**沒測的：** 手機行動網路走對外網址、真資料下的 ETA／推薦、`/chat`、長時間運作（記憶體 2 GB 夠不夠還原 35 萬筆到點紀錄）。
