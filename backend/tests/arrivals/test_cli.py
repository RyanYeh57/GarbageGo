from datetime import date

import pytest

from app.modules.arrivals.__main__ import mondays, parse_args, run_cli


def test_parse_detect_range():
    a = parse_args(["detect", "--from", "2026-11-01", "--to", "2026-11-03"])
    assert (a.command, a.date_from, a.date_to, a.today) == ("detect", date(2026, 11, 1), date(2026, 11, 3), False)


def test_parse_detect_today():
    assert parse_args(["detect", "--today"]).today is True


def test_parse_assign_range():
    a = parse_args(["assign", "--from", "2026-11-02", "--to", "2026-11-30"])
    assert (a.command, a.date_from, a.date_to) == ("assign", date(2026, 11, 2), date(2026, 11, 30))


def test_mondays_in_range():
    assert mondays(date(2026, 11, 1), date(2026, 11, 16)) == [date(2026, 11, 2), date(2026, 11, 9), date(2026, 11, 16)]


@pytest.mark.parametrize("argv", [
    [], ["unknown"], ["detect"], ["detect", "--from", "2026-11-01"], ["detect", "--today", "--from", "2026-11-01", "--to", "2026-11-02"],
    ["assign", "--today"], ["detect", "--from", "2026-11-05", "--to", "2026-11-01"], ["detect", "--from", "11/01", "--to", "2026-11-02"],
])
def test_bad_arguments_return_2(argv, capsys):
    assert run_cli(argv) == 2
    assert "usage" in capsys.readouterr().err.lower()
