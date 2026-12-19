from datetime import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api import chat as chat_api
from app.core.rate_limit import RateLimiter
from app.db.session import get_session
from app.main import create_app
from app.modules.agent.service import ChatUnavailable
from app.modules.gis import valhalla
from tests.agent.fakes import FakeClient, connection_error, resp
from tests.agent.fakes import text as text_block
from tests.conftest import USER

BODY = {"message": "去哪倒", "lat": USER[0], "lon": USER[1], "at": "2026-12-07T18:00:00"}


@pytest.fixture
def chat_client(db_session):
    """Factory: (TestClient, FakeClient) with a fresh limit of 2 requests per minute."""
    with_clients = []

    def _make(responses):
        fake = FakeClient(responses)
        app = create_app()
        app.dependency_overrides[get_session] = lambda: db_session
        app.dependency_overrides[chat_api.claude_client] = lambda: fake
        limiter = RateLimiter(limit=2)
        app.dependency_overrides[chat_api.get_chat_limiter] = lambda: limiter
        c = TestClient(app)
        with_clients.append(c)
        return c, fake

    yield _make
    for c in with_clients:
        c.close()


def test_chat_shape(chat_client):
    c, _ = chat_client([resp([text_block("好")], "end_turn")])
    r = c.post("/chat", json=BODY)
    assert r.status_code == 200
    assert r.json() == {"reply": "好", "tool_results": [], "at": "2026-12-07T18:00:00+08:00"}


def test_chat_rate_limited(chat_client):
    c, fake = chat_client([resp([text_block("好")], "end_turn")] * 3)
    assert [c.post("/chat", json=BODY).status_code for _ in range(3)] == [200, 200, 429]
    assert c.post("/chat", json=BODY).json()["error"]["code"] == "rate_limited"
    assert len(fake.calls) == 2  # blocked requests never reach Claude


def test_chat_unavailable_is_503(chat_client):
    c, _ = chat_client([connection_error()])
    r = c.post("/chat", json=BODY)
    assert r.status_code == 503 and r.json()["error"]["code"] == "chat_unavailable"


def test_chat_without_credentials_is_503(db_session, monkeypatch):
    def no_key():
        raise ChatUnavailable

    monkeypatch.setattr(chat_api, "get_claude_client", no_key)
    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app) as c:
        r = c.post("/chat", json=BODY)
    assert r.status_code == 503 and r.json()["error"]["code"] == "chat_unavailable"


def test_chat_validation_does_not_count(chat_client):
    c, _ = chat_client([resp([text_block("好")], "end_turn")] * 2)
    for _ in range(3):
        assert c.post("/chat", json={**BODY, "message": ""}).status_code == 422
    assert c.post("/chat", json=BODY).status_code == 200


def test_chat_accepts_history(chat_client):
    c, fake = chat_client([resp([text_block("好")], "end_turn")])
    r = c.post("/chat", json={**BODY, "history": [{"question": "q", "reply": "a"}]})
    assert r.status_code == 200 and len(fake.calls[0]["messages"]) == 3


@pytest.mark.parametrize("history", [
    [{"question": "q", "reply": "a"}] * 6,
    [{"question": "q", "reply": "a" * 4001}],
    [{"question": "", "reply": "a"}],
    [{"question": "q" * 501, "reply": "a"}],
])
def test_chat_rejects_bad_history(chat_client, history):
    c, fake = chat_client([])
    assert c.post("/chat", json={**BODY, "history": history}).status_code == 422
    assert fake.calls == []


def test_nearby_returns_candidates(client_with_db, db_session):
    db_session.execute(text(
        "INSERT INTO collection_stops (source_index, area, village, caption, task_type, geom, geocode_level) "
        "VALUES (1, '西區', '測試里', '測試路1號', 'general', ST_SetSRID(ST_MakePoint(120.6736, 24.148), 4326), 'exact')"))
    r = client_with_db.get("/stops/nearby", params={"lat": 24.1477, "lon": 120.6736})
    assert r.status_code == 200
    assert {"id", "address", "lat", "lon", "geocode_level", "today_slots", "distance_m"} <= set(r.json()[0])


def test_recommendation_shape(client_with_db, add_stop, monkeypatch):
    add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])
    monkeypatch.setattr(valhalla, "matrix", lambda o, t, client=None: [(120, 100)] * len(t))
    r = client_with_db.post("/recommendations", json={"lat": 24.1477, "lon": 120.6736,
                                                      "at": "2026-10-05T18:00:00", "deadline": "2026-10-05T19:30:00"})
    body = r.json()
    assert r.status_code == 200
    assert set(body) == {"at", "primary", "alternatives", "message"}
    assert body["primary"]["eta"]["status"] == "schedule_only"
    assert body["primary"]["walk"] == {"duration_s": 120, "distance_m": 100, "method": "valhalla"}
    assert len(body["alternatives"]) <= 2


def test_at_param_is_echoed(client_with_db):
    r = client_with_db.post("/recommendations", json={"lat": 24.1477, "lon": 120.6736, "at": "2026-11-23T11:00:00Z"})
    assert r.json()["at"] == "2026-11-23T19:00:00+08:00"


def test_naive_at_is_read_as_taipei(client_with_db):
    r = client_with_db.post("/recommendations", json={"lat": 24.1477, "lon": 120.6736, "at": "2026-11-23T19:00:00"})
    assert r.json()["at"] == "2026-11-23T19:00:00+08:00"


def test_datetimes_have_taipei_offset(client_with_db):
    r = client_with_db.post("/recommendations", json={"lat": 24.1477, "lon": 120.6736})
    assert r.json()["at"].endswith("+08:00")


def test_invalid_lat_returns_error_format(client):
    r = client.get("/stops/nearby", params={"lat": 999, "lon": 120.6})
    assert r.status_code == 422
    assert set(r.json()) == {"error"}
    assert set(r.json()["error"]) == {"code", "message"}
    assert r.json()["error"]["code"] == "validation_error"


def test_validation_message_does_not_echo_location(client):
    r = client.get("/stops/nearby", params={"lat": 999.123456, "lon": 120.6})
    assert "999.123456" not in r.json()["error"]["message"]


def test_unknown_stop_404(client_with_db):
    r = client_with_db.get("/stops/999999999")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "stop_not_found"


def test_walk_route_coordinates_are_lon_lat(client, monkeypatch):
    def offline(a, b, client=None):
        raise valhalla.ValhallaError("no network in tests")

    monkeypatch.setattr(valhalla, "route", offline)
    r = client.get("/routes/walk", params={"from_lat": 24.1477, "from_lon": 120.6736, "to_lat": 24.15, "to_lon": 120.68})
    lon, lat = r.json()["coordinates"][0]
    assert 119 < lon < 123 and 21 < lat < 26


def test_stop_eta_shape(client_with_db, add_stop):
    sid = add_stop(1, slots=[(1, "general", time(19, 0), time(19, 0))])
    r = client_with_db.get(f"/stops/{sid}/eta")
    assert r.status_code == 200
    assert r.json()["status"] in {"live", "historical", "schedule_only", "stale", "passed", "maybe_passed", "no_data"}
    assert {"eta", "eta_low", "eta_high", "data_time", "scheduled_start", "scheduled_end", "method",
            "seen_at"} <= set(r.json())


def test_openapi_lists_all_endpoints(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/health", "/stops/nearby", "/stops/{stop_id}", "/stops/{stop_id}/eta", "/recommendations", "/routes/walk", "/chat"} <= set(paths)


def test_eta_status_has_historical_fallback(client):
    # No live GPS -> historical average first, schedule only when there is no history (backend-architecture.md §4)
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert schemas["EtaStatus"]["enum"] == ["live", "historical", "schedule_only", "stale", "passed", "maybe_passed",
                                            "no_data"]
    risks = schemas["RecommendationItem"]["properties"]["risks"]["items"]["enum"]
    assert "historical_only" in risks
