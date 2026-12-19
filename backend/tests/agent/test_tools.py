from datetime import date, datetime, time

import pytest

from app.core.clock import TAIPEI
from app.modules.agent.tools import TOOLS, ToolError, parse_day, parse_hhmm, run_tool, strip_coords
from app.modules.gis import valhalla
from tests.conftest import MONDAY, USER

EVENING = [(1, "general", time(19, 0), time(19, 0))]  # Monday 19:00


@pytest.fixture
def matrix(monkeypatch):
    monkeypatch.setattr(valhalla, "matrix", lambda o, t, client=None: [(120, 100)] * len(t))


def test_parse_hhmm_uses_day_of_at():
    assert parse_hhmm("19:05", MONDAY, "deadline") == MONDAY.replace(hour=19, minute=5)


@pytest.mark.parametrize("bad", ["七點", "25:00", "19", "", "19:5x"])
def test_parse_hhmm_rejects(bad):
    with pytest.raises(ToolError):
        parse_hhmm(bad, MONDAY, "deadline")


def test_strip_coords_removes_nested():
    data = {"lat": 1, "primary": {"stop": {"id": 3, "lat": 2, "lon": 3}},
            "stops": [{"stop": {"lon": 4, "address": "x"}}]}
    assert strip_coords(data) == {"primary": {"stop": {"id": 3}}, "stops": [{"stop": {"address": "x"}}]}
    assert data["lat"] == 1  # original untouched


def test_run_tool_recommend(db_session, add_stop, matrix):
    sid = add_stop(1, slots=EVENING)
    out = run_tool(db_session, "recommend_stops", {"deadline": "20:00"}, *USER, MONDAY)
    assert out["primary"]["stop"]["id"] == sid


def test_run_tool_recommend_without_deadline(db_session, add_stop, matrix):
    add_stop(1, slots=EVENING)
    assert run_tool(db_session, "recommend_stops", {}, *USER, MONDAY)["primary"] is not None


def test_run_tool_nearby_limits_to_10(db_session, add_stop):
    for n in range(1, 13):
        add_stop(n, dlat=0.0003 * n, slots=EVENING)
    out = run_tool(db_session, "nearby_stops", {}, *USER, MONDAY)
    assert len(out["stops"]) == 10
    assert out["stops"][0]["eta"]["status"]
    assert out["stops"][0]["stop"]["distance_m"] <= out["stops"][1]["stop"]["distance_m"]


@pytest.mark.parametrize("name,args", [
    ("recommend_stops", {"deadline": "七點"}),
    ("recommend_stops", {"deadline": 7}),
    ("recommend_stops", {"depart": "7pm"}),
    ("recommend_stops", {"depart": 7}),
    ("nearby_stops", {"radius_m": 5000}),
    ("nearby_stops", {"radius_m": "far"}),
    ("nearby_stops", {"radius_m": True}),
    ("nearby_stops", {"lat": 24.0}),
    ("day_schedule", {}),
    ("day_schedule", {"date": 20261208}),
    ("day_schedule", {"date": "2026-12-08", "radius_m": 5000}),
    ("day_schedule", {"date": "2026-12-08", "at": "x"}),
    ("delete_everything", {}),
])
def test_run_tool_rejects_bad_input(db_session, name, args):
    with pytest.raises(ToolError):
        run_tool(db_session, name, args, *USER, MONDAY)


def test_tools_have_no_location_inputs():
    assert {t["name"] for t in TOOLS} == {"recommend_stops", "nearby_stops", "day_schedule"}
    for t in TOOLS:
        assert not {"lat", "lon", "at"} & set(t["input_schema"]["properties"])


def test_run_tool_nearby_returns_recycle_slots(db_session, add_stop):
    # Recycling questions are answered from these slots, so nearby_stops must keep recycle-only stops too.
    both = add_stop(1, dlat=0.0001, slots=EVENING + [(1, "recycle", time(19, 0), time(19, 0))])
    only = add_stop(2, dlat=0.0002, slots=[(1, "recycle", time(20, 0), time(20, 0))])
    out = run_tool(db_session, "nearby_stops", {}, *USER, MONDAY)
    kinds = {s["stop"]["id"]: {t["kind"] for t in s["stop"]["today_slots"]} for s in out["stops"]}
    assert kinds == {both: {"general", "recycle"}, only: {"recycle"}}


def test_tool_descriptions_say_which_tool_knows_recycling():
    desc = {t["name"]: t["description"] for t in TOOLS}
    for word in ("資源回收", "recycle", "today_slots", "表定"):
        assert word in desc["nearby_stops"]
    for name in ("recommend_stops", "day_schedule"):
        assert "一般垃圾" in desc[name] and "資源回收" not in desc[name]


# --- day_schedule (docs/specs/2026-12-17-chat-day-schedule-design.md §4) -------------------------

PAST_MONDAY = date(2026, 11, 30)


@pytest.mark.parametrize("bad", ["2026/12/08", "2026-2-3", "20261208", "2026-02-30", "明天", ""])
def test_parse_day_rejects(bad):
    with pytest.raises(ToolError, match="可查 2026-10-05 到 2026-12-14"):
        parse_day(bad, MONDAY)


def test_parse_day_range_edges():
    assert parse_day("2026-10-05", MONDAY) == date(2026, 10, 5)
    assert parse_day("2026-12-14", MONDAY) == date(2026, 12, 14)
    for bad in ("2026-10-04", "2026-12-15"):
        with pytest.raises(ToolError, match="可查"):
            parse_day(bad, MONDAY)


def test_run_tool_day_schedule_past_actual(db_session, add_stop, add_arrival):
    sid = add_stop(1, slots=EVENING)
    add_arrival(sid, PAST_MONDAY, datetime(2026, 11, 30, 19, 4, tzinfo=TAIPEI))
    out = run_tool(db_session, "day_schedule", {"date": "2026-11-30"}, *USER, MONDAY)
    assert (out["date"], out["weekday"], out["relation"], out["message"]) == ("2026-11-30", 1, "past", None)
    assert out["stops"][0]["stop"]["id"] == sid
    assert out["stops"][0]["arrival"]["source"] == "actual"
    assert out["stops"][0]["arrival"]["arrived_at"] == "2026-11-30T19:04:00+08:00"


def test_run_tool_day_schedule_future_estimated(db_session, add_stop):
    add_stop(1, slots=EVENING)
    out = run_tool(db_session, "day_schedule", {"date": "2026-12-14"}, *USER, MONDAY)
    assert out["relation"] == "future"
    assert out["stops"][0]["arrival"]["source"] == "estimated"


def test_run_tool_day_schedule_skips_stops_without_slot_that_day(db_session, add_stop):
    add_stop(1, dlat=0.0001, slots=[(2, "general", time(19, 0), time(19, 0))])  # Tuesday only, nearest
    far = add_stop(2, dlat=0.002, slots=EVENING)
    out = run_tool(db_session, "day_schedule", {"date": "2026-11-30"}, *USER, MONDAY)
    assert [s["stop"]["id"] for s in out["stops"]] == [far]


def test_run_tool_day_schedule_limits_to_10(db_session, add_stop):
    for n in range(1, 13):
        add_stop(n, dlat=0.0003 * n, slots=EVENING)
    out = run_tool(db_session, "day_schedule", {"date": "2026-11-30"}, *USER, MONDAY)
    assert len(out["stops"]) == 10
    assert out["stops"][0]["stop"]["distance_m"] <= out["stops"][1]["stop"]["distance_m"]


def test_run_tool_day_schedule_holiday(db_session, add_stop):
    add_stop(1, slots=[(5, "general", time(19, 0), time(19, 0))])  # 2026-12-25 is a Friday
    out = run_tool(db_session, "day_schedule", {"date": "2026-12-25"}, *USER,
                   datetime(2026, 12, 20, 12, 0, tzinfo=TAIPEI))
    assert out["stops"] == [] and "國定假日" in out["message"]


def test_run_tool_day_schedule_no_stops_message(db_session):
    out = run_tool(db_session, "day_schedule", {"date": "2026-11-30"}, *USER, MONDAY)
    assert out["stops"] == [] and out["message"] == "附近 500 公尺內那天沒有收一般垃圾的點。"


@pytest.mark.parametrize("ping_min,stale", [(30, True), (55, False)])
def test_run_tool_day_schedule_today_reports_gps_freshness(db_session, add_stop, add_ping, ping_min, stale):
    """Today's `none` must be told apart from a worker that stopped (review finding 2)."""
    add_stop(1, slots=EVENING)
    ping = MONDAY.replace(hour=17, minute=ping_min)
    add_ping("KED-0001", 0, ping)
    out = run_tool(db_session, "day_schedule", {"date": "2026-12-07"}, *USER, MONDAY)
    assert out["relation"] == "today"
    assert (out["latest_gps_at"], out["gps_stale"]) == (ping.isoformat(), stale)


def test_run_tool_day_schedule_today_without_gps_is_stale(db_session, add_stop):
    add_stop(1, slots=EVENING)
    out = run_tool(db_session, "day_schedule", {"date": "2026-12-07"}, *USER, MONDAY)
    assert (out["latest_gps_at"], out["gps_stale"]) == (None, True)


def test_run_tool_day_schedule_past_has_no_gps_freshness(db_session, add_stop):
    add_stop(1, slots=EVENING)
    out = run_tool(db_session, "day_schedule", {"date": "2026-11-30"}, *USER, MONDAY)
    assert (out["latest_gps_at"], out["gps_stale"]) == (None, None)


def test_parse_hhmm_names_field_in_error():
    with pytest.raises(ToolError, match="depart 格式錯誤"):
        parse_hhmm("7pm", MONDAY, "depart")


def test_recommend_tool_has_depart():
    props = next(t for t in TOOLS if t["name"] == "recommend_stops")["input_schema"]["properties"]
    assert set(props) == {"deadline", "depart"}


def test_run_tool_recommend_with_depart(db_session, add_stop, matrix):
    add_stop(1, dlat=0.001, slots=EVENING)
    late = add_stop(2, dlat=0.003, slots=[(1, "general", time(20, 30), time(20, 30))])
    out = run_tool(db_session, "recommend_stops", {"depart": "20:00"}, *USER, MONDAY)
    assert out["primary"]["stop"]["id"] == late
