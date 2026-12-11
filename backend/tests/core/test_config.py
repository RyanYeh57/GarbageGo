from app.core.config import get_settings, load_dotenv


def test_day_index_mapping_matches_research():
    # Values from docs/research/opendata-api-check.md §10 (d1..d7 = Monday..Sunday)
    assert get_settings().schedule_day_index_to_iso_weekday == {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7}


def test_load_dotenv_skips_comments(tmp_path):
    p = tmp_path / ".env"
    p.write_text("# note\n\nA=1\nB=x=y\n", encoding="utf-8")
    assert load_dotenv(p) == {"A": "1", "B": "x=y"}


def test_load_dotenv_missing_file(tmp_path):
    assert load_dotenv(tmp_path / "nope.env") == {}


def test_chat_settings_defaults(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    get_settings.cache_clear()
    try:
        s = get_settings()
        assert s.chat_model == "claude-haiku-5-5" and s.chat_rate_limit_per_min == 10
        assert s.anthropic_api_key == "sk-test"
        assert "sk-test" not in repr(s)
    finally:
        get_settings.cache_clear()


def test_arrival_pass_window_defaults():
    # docs/specs/2026-12-08-eta-passed-window-design.md §4
    s = get_settings()
    assert (s.arrival_pass_before_min, s.arrival_pass_after_min) == (30, 45)


def test_habit_defaults():
    # docs/specs/2026-12-08-eta-maybe-passed-design.md §5.5, §6
    s = get_settings()
    assert (s.habit_gap_min, s.habit_min_records, s.habit_rate_min, s.habit_hold_min) == (10, 4, 0.25, 10)
