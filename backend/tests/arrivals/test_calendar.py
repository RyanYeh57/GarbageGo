from datetime import date

import pytest

from app.modules.arrivals.calendar import is_low_collection_day, load_no_collection_days


def test_bundled_list_has_known_days():
    days = load_no_collection_days()
    assert len(days) == 14
    for d in (date(2026, 10, 10), date(2026, 10, 23), date(2026, 10, 24), date(2026, 11, 28)):
        assert d in days
    assert "颱風" in days[date(2026, 10, 23)]


def test_missing_column_is_rejected(tmp_path):
    p = tmp_path / "days.csv"
    p.write_text("date,reason\n2026-10-10,x\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_no_collection_days(p)


def test_bad_date_is_rejected(tmp_path):
    p = tmp_path / "days.csv"
    p.write_text("date,reason,source\n2026/10/10,x,y\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_no_collection_days(p)


def test_low_rate_with_enough_slots_is_low_day():
    assert is_low_collection_day(n_slots=5000, n_arrivals=250, rate_max=0.10) is True


def test_normal_rate_is_not_low_day():
    assert is_low_collection_day(n_slots=5000, n_arrivals=4000, rate_max=0.10) is False


def test_too_few_slots_is_not_judged():
    assert is_low_collection_day(n_slots=500, n_arrivals=0, rate_max=0.10) is False
