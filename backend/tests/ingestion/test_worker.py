from datetime import datetime

import httpx
import pytest

from app.core.clock import TAIPEI
from app.core.config import Settings
from app.modules.ingestion.worker import FetchError, fetch_snapshot, next_run

URL = "https://example.test/gps"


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


def client_returning(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_returns_array():
    c = client_returning(lambda req: httpx.Response(200, json=[{"car": "A"}]))
    assert fetch_snapshot(c, URL) == [{"car": "A"}]


def test_fetch_empty_array_is_not_error():
    c = client_returning(lambda req: httpx.Response(200, json=[]))
    assert fetch_snapshot(c, URL) == []


def _timeout(req):
    raise httpx.ReadTimeout("slow", request=req)


@pytest.mark.parametrize("handler, reason", [
    (_timeout, "ReadTimeout"),
    (lambda req: httpx.Response(500), "HTTP 500"),
    (lambda req: httpx.Response(200, content=b"<html>"), "bad JSON"),
    (lambda req: httpx.Response(200, json={"error": "x"}), "not an array"),
])
def test_fetch_failures_raise_fetch_error(handler, reason):
    with pytest.raises(FetchError, match=reason):
        fetch_snapshot(client_returning(handler), URL)
