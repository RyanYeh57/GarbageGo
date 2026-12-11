# 即時 GPS 收集 worker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 一個常駐的 `worker` 服務，每 5 分鐘抓台中 83558 GPS、寫進 `vehicle_observations`（`source='api'`），並重算今天的 `stop_arrivals`。

**Architecture:** 新檔 `backend/app/modules/ingestion/worker.py`，分四層：純函式算下一次時間（`next_run`）→ 抓取（`fetch_snapshot`）→ 一輪 DB 工作（`run_round`，同一個交易）→ 不會丟例外的外殼（`round_once`）和迴圈（`run_forever`）。`main()` 接上真的時鐘、`httpx.Client`、DB 和停止訊號。`docker-compose.yml` 加 `worker` 服務，用同一個 image、換 `command`。

**Tech Stack:** Python 3、httpx（已是依賴）、SQLAlchemy 2、PostGIS、pytest、Docker Compose。

**Spec:** `docs/specs/2026-12-11-gps-worker-design.md`

## Global Constraints

- 資料來源 URL：`https://newdatacenter.taichung.gov.tw/api/v1/no-auth/resource.download?rid=c923ad20-2ec6-43b9-b3ab-54527e99f7bc`，不用 API Key。
- 設定預設值：`gps_poll_every_min = 5`、`gps_poll_offset_min = 2`、`gps_fetch_timeout_s = 10`；加在 `Settings`，**不改 `.env`**。
- 抓取失敗**不重試**；一輪失敗只 log，等下一輪；**不疊著跑、不補跑**。
- 寫 GPS 和重算到點**同一個交易**，最後才 commit；出錯 rollback。
- 「今天」＝這輪開始時間的**台北日期**（`TAIPEI`）。
- log **不記座標、`location`、原始回應**（`AGENTS.md` §9.4）。失敗只記錯誤類型＋我們自己寫的簡短原因，不記 DB 例外全文（裡面有 SQL 參數）。
- 舊的、未來的 `time` 照 `parse_observation` 現有規則存，不另外過濾。
- **不加新依賴**、不引入排程套件。
- 不改 `live_gps_max_age_min = 15`。
- 測試指令（在 `backend/`）：`"$USERPROFILE/venvs/garbagego/Scripts/python.exe" -m pytest -q`。目前 252 passed。
- Commit：英文 Conventional Commits，結尾 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。**不要 stage 別人的未提交檔**（`DESIGN.md` d1–d7 那行、`docs/research/opendata-api-check.md`、`docs/proposal/*`、`期末專題.md`）。

## Review Focus

1. **DB 例外的訊息裡有座標**（SQLAlchemy 例外字串會帶 SQL 參數）→ log 只能有例外類型，不能有參數。測試：Task 3 `test_db_error_log_has_type_only`。
2. **陣列裡有非 dict 的項目**（`null`、字串）→ 算「丟掉」，不當掉。測試：Task 3 `test_non_dict_items_are_rejected`。
3. **同一份快照裡同一筆出現兩次** → 只新增 1 筆，不報錯。測試：Task 3 `test_duplicate_inside_one_snapshot`。
4. **台北凌晨的一輪**（UTC 還是前一天）→ 重算的是台北的今天。測試：Task 3 `test_today_is_taipei_date`。
5. **資料庫連不上／還沒 migrate**（開 session 就失敗）→ 這輪失敗、回 False、不丟例外。測試：Task 3 `test_round_once_survives_db_down`。

---

### Task 1: 設定與對齊時間

**Files:**
- Modify: `backend/app/core/config.py`（`Settings` 加 4 個欄位，放在 `valhalla_url` 附近）
- Create: `backend/app/modules/ingestion/worker.py`
- Test: `backend/tests/ingestion/test_worker.py`

**Interfaces:**
- Produces:
  - `Settings.gps_api_url: str`（預設上面的 URL）、`gps_poll_every_min: int = 5`、`gps_poll_offset_min: int = 2`、`gps_fetch_timeout_s: float = 10`
  - `next_run(after: datetime, every_min: int, offset_min: int) -> datetime`：回傳**嚴格晚於** `after` 的最小對齊時間（分鐘 `% every_min == offset_min`、秒和微秒為 0），時區沿用 `after`。

- [ ] **Step 1: 寫失敗的測試**

```python
from datetime import datetime
import pytest
from app.core.clock import TAIPEI
from app.core.config import Settings
from app.modules.ingestion.worker import next_run

def at(h, m, s=0):
    return datetime(2026, 12, 11, h, m, s, tzinfo=TAIPEI)

@pytest.mark.parametrize("now, expected", [
    (at(10, 0), at(10, 2)),
    (at(10, 2), at(10, 7)),
    (at(10, 6, 59), at(10, 7)),
    (at(10, 58), at(11, 2)),
    (at(10, 8), at(10, 12)),  # overran from 10:02 -> skip 10:07, no catch-up
])
def test_next_run_aligns_to_offset(now, expected):
    assert next_run(now, 5, 2) == expected

def test_gps_settings_defaults():
    s = Settings()
    assert s.gps_api_url.endswith("rid=c923ad20-2ec6-43b9-b3ab-54527e99f7bc")
    assert (s.gps_poll_every_min, s.gps_poll_offset_min, s.gps_fetch_timeout_s) == (5, 2, 10)
```

- [ ] **Step 2: 跑測試，確認失敗**

Run: `"$USERPROFILE/venvs/garbagego/Scripts/python.exe" -m pytest tests/ingestion/test_worker.py -q`
Expected: FAIL（`ModuleNotFoundError: app.modules.ingestion.worker`）

- [ ] **Step 3: 實作**

`Settings` 加 4 個欄位（註解指向 spec §4.5）。`worker.py` 開頭 docstring 說明這是 GPS 收集 worker、入口 `python -m app.modules.ingestion.worker`；實作 `next_run`：把 `after` 去掉秒、往後找第一個分鐘符合 `% every_min == offset_min` 且 `> after` 的時間（用 `timedelta` 加，跨小時自然處理）。

- [ ] **Step 4: 跑測試，確認通過**

Run: `"$USERPROFILE/venvs/garbagego/Scripts/python.exe" -m pytest tests/ingestion/test_worker.py -q`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/config.py backend/app/modules/ingestion/worker.py backend/tests/ingestion/test_worker.py
git commit -m "feat(ingestion): add GPS worker settings and run alignment"
```

---

### Task 2: 抓取 83558

**Files:**
- Modify: `backend/app/modules/ingestion/worker.py`
- Test: `backend/tests/ingestion/test_worker.py`

**Interfaces:**
- Consumes: 無
- Produces:
  - `class FetchError(Exception)`：訊息是我們自己寫的簡短原因，例如 `"ReadTimeout"`、`"HTTP 500"`、`"bad JSON"`、`"not an array"`。**不含回應內容。**
  - `fetch_snapshot(client: httpx.Client, url: str) -> list`：`GET url`；`httpx.HTTPStatusError` → `FetchError(f"HTTP {status}")`；其他 `httpx.HTTPError` → `FetchError(type(exc).__name__)`；`ValueError`（壞 JSON）→ `FetchError("bad JSON")`；不是 `list` → `FetchError("not an array")`。Timeout 由 `client` 建立時設定（Task 4），這裡不設。

- [ ] **Step 1: 寫失敗的測試**

用 `httpx.Client(transport=httpx.MockTransport(handler))`。

```python
import httpx
from app.modules.ingestion.worker import FetchError, fetch_snapshot

URL = "https://example.test/gps"

def client_returning(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))

def test_fetch_returns_array():
    c = client_returning(lambda req: httpx.Response(200, json=[{"car": "A"}]))
    assert fetch_snapshot(c, URL) == [{"car": "A"}]

def test_fetch_empty_array_is_not_error():
    c = client_returning(lambda req: httpx.Response(200, json=[]))
    assert fetch_snapshot(c, URL) == []

@pytest.mark.parametrize("handler, reason", [
    (lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=req)), "ReadTimeout"),
    (lambda req: httpx.Response(500), "HTTP 500"),
    (lambda req: httpx.Response(200, content=b"<html>"), "bad JSON"),
    (lambda req: httpx.Response(200, json={"error": "x"}), "not an array"),
])
def test_fetch_failures_raise_fetch_error(handler, reason):
    with pytest.raises(FetchError, match=reason):
        fetch_snapshot(client_returning(handler), URL)
```

（timeout 的 handler 可改寫成一般 `def`，只要它 `raise httpx.ReadTimeout(...)`。）

- [ ] **Step 2: 跑測試，確認失敗**

Run: `"$USERPROFILE/venvs/garbagego/Scripts/python.exe" -m pytest tests/ingestion/test_worker.py -q -k fetch`
Expected: FAIL（`ImportError: cannot import name 'FetchError'`）

- [ ] **Step 3: 實作 `FetchError` 和 `fetch_snapshot`**（照 Interfaces；`raise ... from exc`）

- [ ] **Step 4: 跑測試，確認通過**

Run: `"$USERPROFILE/venvs/garbagego/Scripts/python.exe" -m pytest tests/ingestion/test_worker.py -q`
Expected: 12 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/modules/ingestion/worker.py backend/tests/ingestion/test_worker.py
git commit -m "feat(ingestion): fetch the 83558 GPS snapshot with strict checks"
```

---

### Task 3: 一輪的 DB 工作和安全的 log

**Files:**
- Modify: `backend/app/modules/ingestion/worker.py`
- Test: `backend/tests/ingestion/test_worker.py`

**Interfaces:**
- Consumes: `fetch_snapshot`、`FetchError`（Task 2）；既有 `parse_observation(raw) -> Observation | None`、`insert_observations(session, obs, collected_at, source) -> int`（`app/modules/ingestion/gps.py`）；既有 `detect_arrivals(session, start: date, end: date) -> int`（`app/modules/eta/arrivals.py`，**用 `from app.modules.eta import arrivals` 再呼叫 `arrivals.detect_arrivals`，或在 worker 模組層 import 名稱 `detect_arrivals`，測試用 `monkeypatch.setattr(worker, "detect_arrivals", ...)` 替換**）。
- Produces:
  - `@dataclass(frozen=True) class RoundReport: fetched: int; rejected: int; inserted: int; arrivals: int; seconds: float`
  - `run_round(session: Session, client: httpx.Client, url: str, started_at: datetime) -> RoundReport`：先 fetch（失敗直接丟 `FetchError`，DB 沒碰）→ parse（`None` 算 rejected）→ `insert_observations(..., collected_at=started_at, source="api")` → `detect_arrivals(session, today, today)`，`today = started_at.astimezone(TAIPEI).date()` → `session.commit()`。DB 階段任何例外：`session.rollback()` 後重新丟出。`seconds` 用 `time.perf_counter()`。
  - `round_once(session_factory: Callable[[], ContextManager[Session]], client: httpx.Client, url: str, started_at: datetime) -> bool`：`with session_factory() as session: run_round(...)`；成功 log 一行 INFO 回 `True`；**任何 `Exception`** log 一行 WARNING 回 `False`，不丟出。
  - Logger：`log = logging.getLogger("garbagego.worker")`。
  - 成功 log 格式：`"gps round %s fetched=%d rejected=%d inserted=%d arrivals_today=%d %.1fs"`（第一個是 `started_at.isoformat(timespec="minutes")`）。
  - 失敗 log 格式：`FetchError` → `"gps round %s failed: fetch %s"`（帶 `str(exc)`）；其他 → `"gps round %s failed: %s"`（**只帶 `type(exc).__name__`**）。不用 `log.exception`。

測試資料：沿用 `tests/conftest.py` 的 `add_stop`、`add_ping`、`USER`、`MONDAY`（2026-12-07 18:00 台北，週一 day_index 1）。測試用 `session_factory=lambda: contextlib.nullcontext(db_session)`，不要讓 `run_round` 關掉 fixture 的 session。

輔助：`record(car, dlat, hhmmss, lon=USER[1])` 回一筆 83558 格式的 dict（`"time": f"20261207T{hhmmss}"`、`"X": str(lon)`、`"Y": str(USER[0] + dlat)`、`"location": "臺中市西區 測試路"` 等字串欄位）；`snapshot_client(records)` 回一個 MockTransport client。

- [ ] **Step 1: 寫失敗的測試**

```python
def vo_rows(s):
    return s.execute(text("SELECT car, source, collected_at FROM vehicle_observations ORDER BY car")).all()

def test_round_writes_valid_rows(db_session):
    recs = [record("A", 0, "180000"), record("B", 0, "180000"), record("C", 0, "180000", lon=0.0)]
    rep = run_round(db_session, snapshot_client(recs), URL, MONDAY)
    assert (rep.fetched, rep.rejected, rep.inserted) == (3, 1, 2)
    rows = vo_rows(db_session)
    assert [r.car for r in rows] == ["A", "B"]
    assert all(r.source == "api" and r.collected_at == MONDAY for r in rows)

def test_second_identical_round_inserts_nothing(db_session):
    recs = [record("A", 0, "180000")]
    run_round(db_session, snapshot_client(recs), URL, MONDAY)
    assert run_round(db_session, snapshot_client(recs), URL, MONDAY).inserted == 0

def test_empty_snapshot_is_success(db_session):
    rep = run_round(db_session, snapshot_client([]), URL, MONDAY)
    assert (rep.fetched, rep.inserted) == (0, 0)

def test_round_recomputes_today_arrivals(db_session, add_stop, add_ping):
    stop = add_stop(1, dlat=0, slots=[(1, "general", time(18, 0), time(18, 0))])
    add_ping("KED-0001", -0.002, MONDAY - timedelta(minutes=5))
    rep = run_round(db_session, snapshot_client([record("KED-0001", 0.002, "180000")]), URL, MONDAY)
    assert rep.arrivals == 1
    assert db_session.execute(text("SELECT stop_id, service_date FROM stop_arrivals")).one() == (stop, MONDAY.date())

def test_failure_in_recompute_rolls_back_gps(db_session, monkeypatch):
    monkeypatch.setattr(worker, "detect_arrivals", boom)  # boom raises OperationalError (below)
    with pytest.raises(OperationalError):
        run_round(db_session, snapshot_client([record("A", 0, "180000")]), URL, MONDAY)
    assert vo_rows(db_session) == []

def test_fetch_failure_writes_nothing_and_round_once_returns_false(db_session):
    c = client_returning(lambda req: httpx.Response(500))
    assert round_once(lambda: nullcontext(db_session), c, URL, MONDAY) is False
    assert vo_rows(db_session) == []

def test_success_log_has_counts_but_no_location(db_session, caplog):
    caplog.set_level(logging.INFO, logger="garbagego.worker")
    assert round_once(lambda: nullcontext(db_session), snapshot_client([record("A", 0, "180000")]), URL, MONDAY)
    assert "inserted=1" in caplog.text
    assert "測試路" not in caplog.text and str(USER[1]) not in caplog.text and str(USER[0]) not in caplog.text

# Review Focus 1
def test_db_error_log_has_type_only(db_session, monkeypatch, caplog):
    monkeypatch.setattr(worker, "detect_arrivals", boom)
    assert round_once(lambda: nullcontext(db_session), snapshot_client([record("A", 0, "180000")]), URL, MONDAY) is False
    assert "OperationalError" in caplog.text
    assert "120.6736" not in caplog.text and "SECRET-SQL" not in caplog.text

# Review Focus 2
def test_non_dict_items_are_rejected(db_session):
    rep = run_round(db_session, snapshot_client([record("A", 0, "180000"), None, "x"]), URL, MONDAY)
    assert (rep.fetched, rep.rejected, rep.inserted) == (3, 2, 1)

# Review Focus 3
def test_duplicate_inside_one_snapshot(db_session):
    r = record("A", 0, "180000")
    assert run_round(db_session, snapshot_client([r, r]), URL, MONDAY).inserted == 1

# Review Focus 4
def test_today_is_taipei_date(db_session, monkeypatch):
    seen = []
    monkeypatch.setattr(worker, "detect_arrivals", lambda s, a, b: seen.append((a, b)) or 0)
    run_round(db_session, snapshot_client([]), URL, datetime(2026, 12, 11, 0, 1, tzinfo=TAIPEI).astimezone(UTC))
    assert seen == [(date(2026, 12, 11), date(2026, 12, 11))]

# Review Focus 5
def test_round_once_survives_db_down(caplog):
    def down():
        raise OperationalError("connect", {}, Exception("refused"))
    assert round_once(down, snapshot_client([]), URL, MONDAY) is False
    assert "failed" in caplog.text
```

`boom` 的定義：`def boom(*a, **k): raise OperationalError("INSERT SECRET-SQL", {"lon": 120.6736}, Exception("x"))`。

- [ ] **Step 2: 跑測試，確認失敗**

Run: `"$USERPROFILE/venvs/garbagego/Scripts/python.exe" -m pytest tests/ingestion/test_worker.py -q`
Expected: 新測試 FAIL（`ImportError: cannot import name 'run_round'`），Task 1–2 的 12 個不受影響

- [ ] **Step 3: 實作 `RoundReport`、`run_round`、`round_once`**（照 Interfaces）

- [ ] **Step 4: 跑測試，確認通過**

Run: `"$USERPROFILE/venvs/garbagego/Scripts/python.exe" -m pytest tests/ingestion/test_worker.py -q`
Expected: 24 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/modules/ingestion/worker.py backend/tests/ingestion/test_worker.py
git commit -m "feat(ingestion): store each GPS round and recompute today's arrivals"
```

---

### Task 4: 迴圈、入口和 Docker 服務

**Files:**
- Modify: `backend/app/modules/ingestion/worker.py`
- Modify: `docker-compose.yml`（在 `api` 後面加 `worker`）
- Test: `backend/tests/ingestion/test_worker.py`

**Interfaces:**
- Consumes: `next_run`（Task 1）、`round_once`（Task 3）、`Settings.gps_*`（Task 1）、既有 `get_engine()`、`TAIPEI`
- Produces:
  - `run_forever(round_fn: Callable[[datetime], object], *, every_min: int, offset_min: int, now: Callable[[], datetime], wait: Callable[[float], bool]) -> None`：
    1. 一開始先 `round_fn(now())`。
    2. 迴圈：`t = now()`（每圈只讀一次時鐘）；`target = next_run(t, every_min, offset_min)`；`if wait((target - t).total_seconds()): return`（`wait` 回 `True` 表示收到停止）；`round_fn(target)`。
    - 傳給 `round_fn` 的是**對齊時間**，當作 `collected_at`。
  - `main() -> int`：設定 logging（`logging.basicConfig(level=INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")`，並把 `httpx` logger 設成 WARNING，免得每輪多一行請求 log）；用模組層 import 的 `get_settings()` 讀設定（測試會替換它）；`database_url` 空 → log error、回 `1`；`engine = get_engine()`；`stop = threading.Event()`；`SIGTERM`、`SIGINT` 都 `stop.set()`；`with httpx.Client(timeout=settings.gps_fetch_timeout_s) as client:` 呼叫 `run_forever(lambda at: round_once(lambda: Session(engine), client, settings.gps_api_url, at), ..., now=lambda: datetime.now(TAIPEI), wait=stop.wait)`；回 `0`。
  - 檔尾 `if __name__ == "__main__": sys.exit(main())`。

- [ ] **Step 1: 寫失敗的測試**

```python
def test_run_forever_runs_now_then_on_alignment_until_stopped():
    clock = iter([at(10, 0, 30), at(10, 0, 40), at(10, 2, 10)])
    ran, waits = [], []
    def wait(s):
        waits.append(s)
        return len(waits) == 2  # stop during the second wait
    run_forever(ran.append, every_min=5, offset_min=2, now=lambda: next(clock), wait=wait)
    assert ran == [at(10, 0, 30), at(10, 2)]
    assert waits == [80.0, 290.0]

def test_main_exits_1_without_database_url(monkeypatch):
    monkeypatch.setattr(worker, "get_settings", lambda: Settings(database_url=""))
    assert worker.main() == 1
```

- [ ] **Step 2: 跑測試，確認失敗**

Run: `"$USERPROFILE/venvs/garbagego/Scripts/python.exe" -m pytest tests/ingestion/test_worker.py -q -k "run_forever or main"`
Expected: FAIL（`ImportError: cannot import name 'run_forever'`）

- [ ] **Step 3: 實作 `run_forever`、`main`；`docker-compose.yml` 加 `worker` 服務**

compose 照 spec §4.6 原文（`build: ./backend`、`command: python -m app.modules.ingestion.worker`、`restart: unless-stopped`、`env_file: .env`、`depends_on: db: condition: service_healthy`）。不開 port。

- [ ] **Step 4: 跑全部測試**

Run: `"$USERPROFILE/venvs/garbagego/Scripts/python.exe" -m pytest -q`
Expected: 278 passed（252 + 26）

- [ ] **Step 5: 本機起得來**（Docker Desktop 不會自己開：先 PowerShell `Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"`，等 `docker info` 成功）

Run（repo 根目錄）：`docker compose config --quiet && docker compose up -d --build worker && docker compose logs --tail 5 worker`
Expected: config 無錯；log 有一行 `gps round ... fetched=... inserted=...` 或 `failed: fetch ...`（非收運時段 inserted 可能是 0）；`docker compose ps worker` 是 running。

- [ ] **Step 6: Commit**

```bash
git add backend/app/modules/ingestion/worker.py backend/tests/ingestion/test_worker.py docker-compose.yml
git commit -m "feat(ingestion): run the GPS worker as a compose service"
```

---

### Task 5: 文件和實跑驗收

**Files:**
- Modify: `docs/architecture/backend-architecture.md`（worker 段落 49–63、251 的「連續 3 次失敗」、285–286）
- Modify: `README.md`（怎麼啟動 worker、怎麼看 log：`docker compose logs -f worker`）
- Modify: `docs/plans/2026-11-25-work-items.md`（A6 狀態）
- Modify: `DESIGN.md`（worker 狀態、changelog）——**用 `git show HEAD:DESIGN.md` → 改 → `git hash-object -w` → `git update-index --cacheinfo 100644,<blob>,DESIGN.md` 只 stage 自己的改動**，工作目錄的檔案也要同步改，保留別人的 d1–d7 行。
- Modify: `docs/specs/2026-12-11-gps-worker-design.md`（狀態行）

**Interfaces:**
- Consumes: Task 4 的服務

- [ ] **Step 1: 實跑驗收（收運時段 17:00–21:00）**，照 spec §5 六項逐一記錄結果：

| # | 指令 | 通過條件 |
|---|---|---|
| 1 | `docker compose ps worker`；`docker compose logs --since 30m worker` | running；每 5 分鐘一行 |
| 2 | `docker exec -i garbagego-db-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'`，stdin 給 `SELECT collected_at, count(*), max(observed_at) FROM vehicle_observations WHERE source='api' AND collected_at > now() - interval '35 min' GROUP BY 1 ORDER BY 1;` | ≥ 3 輪 > 0 筆；`max(observed_at)` 往前走 |
| 3 | `curl -s http://127.0.0.1:8000/health` | `latest_gps_at` 跟現在差 ≤ 15 分 |
| 4 | 隔 10 分鐘各查一次 `SELECT count(*) FROM stop_arrivals WHERE service_date = current_date` | 變多 |
| 5 | 挑剛有車經過的 stop_id，`curl -s http://127.0.0.1:8000/stops/<id>/eta` | `status` 是 `live`／`passed`／`maybe_passed`，不是 `stale` |
| 6 | `docker compose stop api` 等一輪看 worker log；`docker compose start api`；`docker compose stop worker` 打 `/health` | worker 照寫；api 照答 |

不在收運時段就先做到 #1、#3、#6，其餘標「待收運時段驗收」。

- [ ] **Step 2: 更新文件**：worker 狀態依驗收結果標 `Verified` 或 `Implemented / Unverified`；架構文件把「連續 3 次失敗」改成「`/health` 的 `latest_gps_at` 看資料是否過期；連續失敗計數不做（spec §2）」。

- [ ] **Step 3: 全部測試**

Run: `"$USERPROFILE/venvs/garbagego/Scripts/python.exe" -m pytest -q`
Expected: 278 passed

- [ ] **Step 4: Commit**（只 add 上面列的檔，`DESIGN.md` 用 cacheinfo 方式）

```bash
git add README.md docs/architecture/backend-architecture.md docs/plans/2026-11-25-work-items.md docs/specs/2026-12-11-gps-worker-design.md
git commit -m "docs(ingestion): document the GPS worker and its acceptance"
```
