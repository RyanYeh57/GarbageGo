# 推薦：用 depart 查不到時，告訴使用者最晚幾點出發

- 日期：2026-12-18
- 狀態：Implemented / Unverified（使用者 2026-12-18 確認設計；計畫：`docs/plans/2026-12-18-latest-depart.md`；實作結果見 §8）
- 分支：`feat/chat-depart-time`（PR #33，接在 depart 功能後面）
- 相關：`2026-12-18-chat-depart-time-design.md`、`2026-12-08-recommendation-design.md` §4–§5

## 1. 為什麼要做

用真的 Claude 測「今天 19:00 出發去倒」「我晚上 8 點才下班」時，`recommend_stops(depart=…)` 回「沒有趕得上的點」，Claude 就自己建議一個時間（例如「17:00 出發」）。但那個時間其實也趕不上，因為 17:05 那班車的 `eta_low` 是 16:56。

使用者選 B：由後端算出「最晚幾點出發還趕得上」，不讓 Claude 自己猜。

## 2. 目標 / 不做 / 絕對不行

- 目標：用 `depart` 查不到趕得上的點時，`message` 多一句「最晚 HH:MM 出發，可以趕上 某地址（車預計 HH:MM 到）」。
- 不做：每個推薦點都附最晚出發時間（使用者選 1，不選 2）。不改 API 回傳格式。
- 不做：沒填 `depart`（現在出發）卻查不到時，不給這句。因為最晚時間一定已經過了。
- 絕對不行：給出一個其實趕不上的時間。算法要跟可行性判斷用同一套（`eta_low`、步行、3 分鐘緩衝）。

## 3. 方案

| | 做法 | 結果 |
|---|---|---|
| 1. 只在查不到時給，放在 `message`（**使用者選這個**） | 查不到時多算一次，結果寫進 message 文字 | API 格式不變，前端不用改 |
| 2. 每個推薦點都附 | `RecommendationItem` 加 `latest_depart` 欄位 | 要改 API 與前端，比需要的多 |
| A. 只改 prompt，不准 Claude 建議時間 | 不動後端 | 使用者選 B，不採用 |

## 4. 設計

在 `recommendation/service.py` 的 `recommend()`，下面三個條件**同時成立**時才算：
1. 沒有趕得上的點。
2. `start != at`，也就是有給比現在晚的 `depart`。
3. 不是國定假日，附近也有點（這兩種情況原本就提早回傳了，不受影響）。

算法：
1. **候選點：** 從現在出發、走路 0 秒的情況下還來得及的點，也就是用 `at` 取代 `start` 過濾 `open_stops`；有 `deadline` 時一樣要符合。**先依 `eta_low` 由晚到早排序**（同時間的話近的優先），再取前 `recommend_max_walk_targets`（10）個。若照距離取最近 10 個，較晚的車會被擠掉；實作時用真資料測到這個問題，已修正，見 §8。
2. **步行時間：** 用同一個 `walk_fn`。主流程已經算過的點，直接沿用結果，不重算。
3. **每點最晚出發：** `latest = eta_low − walk_s − recommend_buffer_s`。
4. **只留** `at <= latest < start` 的點：現在出發還趕得上，但 depart 出發就趕不上。
5. 選 `latest` 最大的那個點。平手時用 `rank` 的順序決定（走路短、資料新、stop id）。
6. 時間無條件捨去到分鐘（`%H:%M`）。捨去後只會更早出發，比較保險。

`message` 格式：

```
{depart:%H:%M} 出發，附近 {radius_m} 公尺內沒有確定趕得上的收運點。最晚 {latest:%H:%M} 出發，可以趕上{address}（車預計 {eta:%H:%M} 到）。
```

找不到符合的點時，`message` 跟現在一樣，不加這句。

`/chat` 的系統提示加一條：「沒有趕得上的點時，不要自己建議出發時間；message 有給最晚出發時間就照著講」。

## 5. 要改的檔案

| 檔案 | 改動 |
|---|---|
| `backend/app/modules/recommendation/service.py` | 查不到時算最晚出發，加新的 message 常數 |
| `backend/app/modules/agent/service.py` | `SYSTEM_PROMPT` 加一條 |
| `backend/tests/recommendation/test_service.py` | 新測試（見 §6） |
| `backend/tests/agent/test_service.py` | prompt 關鍵字測試 |
| `docs/architecture/api-reference.md` | message 表格加新的一句 |
| `docs/specs/2026-12-08-chat-design.md` §6、`DESIGN.md` | 同步 |

## 6. 驗收

- 用 depart 查不到、但現在出發趕得上某點 → message 有「最晚 HH:MM 出發，可以趕上 X」，時間 = `eta_low − 走路 − 180 秒`，捨去到分鐘。
- 有兩個點都符合 → 選最晚出發的那個。
- 現在出發也趕不上任何點 → message 跟原本一樣。
- 沒給 depart → message 跟原本一樣（`NONE_FEASIBLE_MESSAGE`）。
- 有 `deadline` 時，超過 deadline 的點不能當建議。
- 主流程已經走過的點，不再傳給 `walk_fn`。
- 用真的 Claude 重問「今天 19:00 出發去倒」「我晚上 8 點才下班」：回答的時間要跟 message 一致，不能自己編時間。

## 7. 留給實作的人

- 常數名稱、helper 函式怎麼切。
- 多查一次 Valhalla 失敗時，照現有 `walk_fn` 的 fallback（直線 × 1.3）處理，不另外寫。

## 8. 實作結果（2026-12-18）

- pytest：379 passed（新增 8 個測試：最晚出發 7 個、prompt 1 個；depart 舊測試 2 個改成新句子）。
- **候選點順序修正：** 計畫原本照距離取最近 10 個。用真資料跑（13:17、中華路一段143號附近）時，系統說「最晚 16:57 出發」，但 18:55 出發其實趕得上中山路359號（它是第 19 近的點）。改成依 `eta_low` 由晚到早取 10 個，並加測試 `test_recommend_latest_departure_looks_past_ten_early_stops`。
- 修正後真資料：19:00 出發 →「最晚 18:56 出發，可以趕上民族路280號（車預計 19:13 到）」。另外直接查了邊界：18:56 出發推薦民族路280號，18:57 出發趕不上，兩者一致。
- 真的 Claude（Haiku 5.5，修正前那一版）：「今天 19:00 出發去倒」「我晚上8點才下班」兩題都呼叫 `recommend_stops(depart)`，回答的最晚出發時間跟 message 一樣，沒有自己編時間。修正後沒有重打 Claude，因為只改了 message 裡的數字，Claude 的行為不受影響。
- 已知限制：只檢查 `eta_low` 最晚的 10 個點。若第 11 個點車只早一點到、但走路近很多，可能漏掉；即使如此，給出的時間仍然趕得上，只是不一定是最晚。
- 最後審查（opus）：沒有 Critical/Important。依使用者決定修了 prompt 一句：「今天這附近沒有趕得上的車」改成「這附近沒有確定趕得上的車」（有 deadline 或 maybe_passed 時原句說得太滿）。其餘 3 個 Minor 未修：cap 漏點時提示偏早、捨去後可能顯示剛過去的分鐘、缺 status 過濾與部分沿用走路時間的測試。
