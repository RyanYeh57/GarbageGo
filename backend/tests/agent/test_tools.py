from datetime import time

import pytest

from app.modules.agent.tools import TOOLS, ToolError, parse_deadline, run_tool, strip_coords
from app.modules.gis import valhalla
from tests.conftest import MONDAY, USER

EVENING = [(1, "general", time(19, 0), time(19, 0))]  # Monday 19:00


@pytest.fixture
def matrix(monkeypatch):
    monkeypatch.setattr(valhalla, "matrix", lambda o, t, client=None: [(120, 100)] * len(t))


def test_parse_deadline_uses_day_of_at():
    assert parse_deadline("19:05", MONDAY) == MONDAY.replace(hour=19, minute=5)


@pytest.mark.parametrize("bad", ["七點", "25:00", "19", "", "19:5x"])
def test_parse_deadline_rejects(bad):
    with pytest.raises(ToolError):
        parse_deadline(bad, MONDAY)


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
    ("nearby_stops", {"radius_m": 5000}),
    ("nearby_stops", {"radius_m": "far"}),
    ("nearby_stops", {"radius_m": True}),
    ("nearby_stops", {"lat": 24.0}),
    ("delete_everything", {}),
])
def test_run_tool_rejects_bad_input(db_session, name, args):
    with pytest.raises(ToolError):
        run_tool(db_session, name, args, *USER, MONDAY)


def test_tools_have_no_location_inputs():
    assert {t["name"] for t in TOOLS} == {"recommend_stops", "nearby_stops"}
    for t in TOOLS:
        assert not {"lat", "lon", "at"} & set(t["input_schema"]["properties"])
