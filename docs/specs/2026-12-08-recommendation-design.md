# 推薦（`POST /recommendations`）設計

> **日期：** 2026-12-08
> **狀態：** 已確認（2026-12-08）、已實作（`docs/plans/2026-12-08-recommendation-implementation.md`）
> **對應：** `docs/architecture/backend-architecture.md` §4（推薦規則 v1）、`docs/architecture/api-reference.md` §2.5、§3.2、§3.3；工作清單 E1、C3、C5

## 1. 要做什麼、為什麼

使用者給位置（和可選的「最晚幾點要倒完」），系統回 **1 個主推薦 + 最多 2 個備案**，每個附步行時間、車的 ETA、還能等多久、風險和一句理由。

為什麼：這是 GarbageGo 的核心功能。只看「最近的點」會推到車已經走了的點；要把步行時間、車的 ETA 和資料可靠度一起算（`AGENTS.md` §9.3）。

## 2. 目標 / 不做 / 絕對不行

| 類別 | 內容 |
|---|---|
| 目標 | 換掉 `fixtures.recommendation()`，回應格式（`RecommendationResponse`）**不改** |
| 目標 | 新增 `gis.walk_times`：一次算多個點的步行時間 |
| 不做 | 趕上率評估（另開一輪，用測試段資料） |
| 不做 | 資源回收（v1 只推一般垃圾，`backend-architecture.md` §1） |
| 不做 | 用 LLM 寫理由（理由用固定句型） |
| 絕對不行 | 全部不可行時硬推一個點 |
| 絕對不行 | 推 `passed`、`maybe_passed`、`no_data` 的點（`maybe_passed` 不在排序表 `STATUS_ORDER` 裡，會自動排除；2026-12-10） |
| 絕對不行 | Log 記使用者座標（`AGENTS.md` §9.4） |

## 3. 方案（已選 A）

| 方案 | 做法 | 取捨 |
|---|---|---|
| **A. Valhalla matrix（選這個）** | 1 次呼叫 `/sources_to_targets` 算多個點；失敗改直線 | 照真的路走比較準；要依賴外部伺服器 |
| B. 只用直線 × 1.3 | 不呼叫外部 | 最快，但每個推薦都帶 `walk_fallback` |

選 A 的原因：規則本來就是「Valhalla 掛了才降級」，A 掛掉就等於 B。**2026-12-08 實測** FOSSGIS 公用伺服器支援 `/sources_to_targets`（1 個起點 × 3 個點，0.76 秒，HTTP 200）。

## 4. 流程

```text
1. at 是國定假日 → primary = null、alternatives = []、message = 假日訊息
2. find_nearby_stops(lat, lon, radius_m, at)        # 直線距離由近到遠，最多 50 個
3. estimate_many(全部候選 id, at)                    # 只查 DB，便宜
4. 丟掉 passed、maybe_passed、no_data，以及「就算走路 0 秒也來不及」的點（slack 為負，或 eta 晚於 deadline）
5. 剩下的取直線最近的 10 個                           # 設定檔 recommend_max_walk_targets
6. walk_times(起點, 這 10 個)                         # 1 次 Valhalla matrix
7. 每個點算 slack、feasible、risks
8. 排序 → 第 1 個可行的當 primary，後面 2 個可行的當 alternatives
9. 沒有可行的 → primary = null、alternatives = []、message 說明
```

第 5 步先用直線挑 10 個，是為了不讓 Valhalla 一次算 50 個點。最後的排序看時間，不看直線距離。

## 5. 計算規則

**還能等多久（`slack_s`）：**

```text
slack_s = eta_low − (at + 步行秒數) − 安全緩衝
```

- 安全緩衝預設 180 秒，設定檔 `recommend_buffer_s`。
- 用 `eta_low`（最早可能到），偏保守。

**可不可行（`feasible`）：**

- `slack_s ≥ 0`，而且
- 有給 `deadline` 時：`eta ≤ deadline`（車預計晚於最晚時間，就來不及在時限內倒完）。

**排序：**

1. 可行的在前
2. 步行秒數短的在前
3. 資料新的在前：`live` > `stale` > `historical` > `schedule_only`
4. 收運點 `id` 小的在前（讓結果固定）

**風險（`risks`，照 `api-reference.md` §3.3，順序固定）：**

| 條件 | 風險 |
|---|---|
| `status = stale` | `gps_stale` |
| `status = historical` | `historical_only` |
| `status = schedule_only` | `schedule_only` |
| `geocode_level` 是 `approx_*` | `approx_location` |
| 步行是 `fallback` | `walk_fallback` |

**理由（`reason`）：** 固定句型，不用 LLM。例：

- 主推薦：「走路 4 分鐘，車子預計 19:12 到（依過去紀錄），到了大約等 8 分鐘。」
- 備案：前面加「備案：」。
- 資料來源字樣：`live` →「即時 GPS」；`historical` →「依過去紀錄」；`schedule_only` →「只有表定時間」；`stale` →「GPS 已過期」。

**訊息（`message`）：**

| 情況 | 訊息 |
|---|---|
| 國定假日 | 沿用 `backend-architecture.md` §1 的文字 |
| 附近沒有今天收一般垃圾的點 | 「附近 {radius_m} 公尺內今天沒有收一般垃圾的點。」 |
| 有點但都不可行 | 「附近 {radius_m} 公尺內目前沒有確定趕得上的收運點。」 |
| 有可行的點 | `null` |

## 6. `gis.walk_times`

```python
def walk_times(origin: Point, targets: dict[int, Point]) -> dict[int, WalkEstimate]
```

- 1 次 POST `{valhalla_url}/sources_to_targets`，`costing = pedestrian`，逾時 5 秒（同 `/routes/walk`）。
- 整個呼叫失敗：全部改用直線 × 1.3 ÷ 1.2 m/s，`method = fallback`。
- 單一點回 `null`（走不到）：只有那個點改用直線。
- 失敗只記錯誤類型，不記座標（同 `valhalla.route`）。

## 7. 程式放哪

| 檔案 | 內容 |
|---|---|
| `backend/app/modules/gis/valhalla.py` | 加 `matrix()` |
| `backend/app/modules/gis/service.py` | 加 `walk_times()` |
| `backend/app/modules/recommendation/service.py`（新） | `recommend()`：流程、計算、排序、理由 |
| `backend/app/api/recommendations.py` | 改呼叫 `recommend()` |
| `backend/app/core/config.py` | 加 `recommend_buffer_s = 180`、`recommend_max_walk_targets = 10` |

`recommendation` 只呼叫 `gis` 和 `eta` 的 service，不直接寫 SQL（`backend-architecture.md` §3）。

## 8. 測試

| 測試 | 怎麼測 |
|---|---|
| 計算與排序 | 純函式，不用 DB：slack、feasible、deadline、排序、風險、理由 |
| `walk_times` | `httpx.MockTransport` 假裝 Valhalla：成功、整個失敗、單點 `null` |
| 整條流程 | `client_with_db` 塞收運點、時段、GPS；Valhalla 用假的；驗主推薦、備案、全部不可行、假日 |

Mock 測試只證明程式邏輯，不代表真的 Valhalla 整合測過。真的 Valhalla 在本機手動打一次 API 確認。

## 9. 已知限制

- ETA 提前 10 分鐘時有 22.5% 會誤判「已經過了」（2026-12-08 到點規則改後降到 16.9%，`docs/research/eta-evaluation.md`），這些點會被排除，推薦可能少選了其實還來得及的點。
- 用 `eta_low` 很保守：車的時段已經開始、但還沒到時，常會被判「不可行」。
- 公用 Valhalla 伺服器沒有服務保證；掛掉時全部降級成直線。
- 趕上率評估（2026-12-15，測試段）：`full` 99.9%、直線最近 93.6%（只算當天有偵測到點的主推薦，約 22% 沒有、不算進去），但等待中位數約 55 分、P90 約 4.5 小時。見 `docs/research/recommendation-evaluation.md`。

## 10. 留給實作者決定

- 理由的確切字句（照 §5 的意思即可）。
- 測試資料的細節。

## 11. 實作後手動確認（2026-12-08）

本機開發 DB + 公用 Valhalla，起點臺中車站（公開地點），`at` = 2026-11-16 18:00（測試段的星期一）：

| 項目 | 結果 |
|---|---|
| 花費時間 | 1.74 秒（含 1 次 Valhalla matrix） |
| 步行方法 | 3 個點都是 `valhalla` |
| 主推薦 | 成功路24號：走 186 秒、`live`、slack 8,012 秒；理由「走路 3 分鐘，車子預計 20:38 到（即時 GPS），到了大約等 155 分鐘。」 |
| 備案 | 成功路50號（走 226 秒、`live`）；大智路1號（走 229 秒、`schedule_only`，車預計 19:26） |

**觀察：** 排序只看「步行短」，不看「要等多久」。這次主推薦要等約 155 分鐘，備案大智路1號只多走 43 秒、少等約 72 分鐘。**架構師決定（2026-12-08）：v1 維持 §5 的排序，不改。**
