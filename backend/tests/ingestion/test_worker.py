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
