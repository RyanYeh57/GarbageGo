import json
import logging
import os
from dataclasses import replace
from datetime import time

import pytest

from app.api.schemas import ChatTurn
from app.core.config import get_settings
from app.modules.agent import service
from app.modules.agent.service import SYSTEM_PROMPT, ChatUnavailable, chat, get_claude_client
from app.modules.gis import valhalla
from tests.agent.fakes import FakeClient, connection_error, resp, text, thinking, tool_use
from tests.conftest import MONDAY, USER

EVENING = [(1, "general", time(19, 0), time(19, 0))]  # Monday 19:00


@pytest.fixture
def matrix(monkeypatch):
    monkeypatch.setattr(valhalla, "matrix", lambda o, t, client=None: [(120, 100)] * len(t))


@pytest.fixture
def claude_env(monkeypatch, tmp_path):
    """Like the api container: no Anthropic env vars and no config dir at the default place
    (so no `ant auth login` profile). The key in settings is set by the test."""
    for name in [k for k in os.environ if k.startswith("ANTHROPIC_")]:
        monkeypatch.delenv(name)
    for home in ("HOME", "USERPROFILE", "APPDATA"):  # default config dir lives under these
        monkeypatch.setenv(home, str(tmp_path))
    get_claude_client.cache_clear()

    def use_key(key: str):
        monkeypatch.setattr(service, "get_settings", lambda: replace(get_settings(), anthropic_api_key=key))

    yield use_key
    get_claude_client.cache_clear()


def test_no_credentials_is_chat_unavailable(claude_env):
    # anthropic 2.18 builds a client with no credentials and only fails when sending (TypeError -> plain 500).
    claude_env("")
    with pytest.raises(ChatUnavailable):
        get_claude_client()


def test_api_key_gives_a_client(claude_env):
    claude_env("sk-test")
    assert get_claude_client().api_key == "sk-test"


def test_chat_direct_answer(db_session):
    c = FakeClient([resp([thinking(), text("好的")], "end_turn")])
    r = chat(db_session, c, "你好", *USER, MONDAY)
    assert r.reply == "好的" and r.tool_results == [] and r.at == MONDAY
    kw = c.calls[0]
    assert kw["model"] == "claude-haiku-5-5" and kw["output_config"] == {"effort": "low"}
    assert "thinking" not in kw and "temperature" not in kw
    assert "2026-12-07 18:00" in str(kw["messages"][0]["content"])


def test_chat_runs_tool_and_returns_results(db_session, add_stop, matrix):
    sid = add_stop(1, slots=EVENING)
    first = resp([thinking(), tool_use("t1", "recommend_stops", {})], "tool_use")
    c = FakeClient([first, resp([text("去測試路1號")], "end_turn")])
    r = chat(db_session, c, "去哪倒", *USER, MONDAY)
    assert r.reply == "去測試路1號"
    assert r.tool_results[0]["tool"] == "recommend_stops" and r.tool_results[0]["input"] == {}
    assert r.tool_results[0]["result"]["primary"]["stop"]["id"] == sid
    assert "lat" in r.tool_results[0]["result"]["primary"]["stop"]  # App keeps coordinates
    second = c.calls[1]["messages"]
    assert second[1] == {"role": "assistant", "content": first.content}  # thinking passed back as-is
    assert second[2]["role"] == "user" and second[2]["content"][0]["tool_use_id"] == "t1"


def test_chat_runs_parallel_tools_in_one_message(db_session, add_stop, matrix):
    add_stop(1, slots=EVENING)
    both = resp([tool_use("a", "recommend_stops", {}), tool_use("b", "nearby_stops", {})], "tool_use")
    c = FakeClient([both, resp([text("ok")], "end_turn")])
    r = chat(db_session, c, "q", *USER, MONDAY)
    assert [b["tool_use_id"] for b in c.calls[1]["messages"][2]["content"]] == ["a", "b"]
    assert [t["tool"] for t in r.tool_results] == ["recommend_stops", "nearby_stops"]


def test_chat_sends_no_coordinates(db_session, add_stop, matrix):
    add_stop(1, slots=EVENING)
    c = FakeClient([resp([tool_use("t1", "nearby_stops", {})], "tool_use"), resp([text("ok")], "end_turn")])
    chat(db_session, c, "附近有什麼", *USER, MONDAY)
    sent = json.dumps([k["messages"] for k in c.calls], ensure_ascii=False, default=str)
    assert '"lat"' not in sent and '"lon"' not in sent
    assert str(USER[0]) not in sent and str(USER[1]) not in sent
    assert "測試路1號" in sent  # the stop itself did reach Claude


def test_chat_tool_error_goes_back_to_claude(db_session):
    c = FakeClient([resp([tool_use("t1", "recommend_stops", {"deadline": "七點"})], "tool_use"),
                    resp([text("請用 HH:MM")], "end_turn")])
    r = chat(db_session, c, "七點前", *USER, MONDAY)
    block = c.calls[1]["messages"][2]["content"][0]
    assert block["is_error"] is True and "HH:MM" in block["content"]
    assert r.tool_results == [{"tool": "recommend_stops", "input": {"deadline": "七點"}, "error": block["content"]}]


def test_chat_forces_answer_after_max_rounds(db_session, add_stop, matrix):
    loop = [resp([tool_use(f"t{i}", "nearby_stops", {})], "tool_use") for i in range(3)]
    c = FakeClient(loop + [resp([text("最後回答")], "end_turn")])
    r = chat(db_session, c, "q", *USER, MONDAY)
    assert r.reply == "最後回答" and len(c.calls) == 4 and len(r.tool_results) == 3
    assert [k["tool_choice"] for k in c.calls] == [{"type": "auto"}] * 3 + [{"type": "none"}]


def test_chat_refusal_returns_fixed_reply(db_session):
    c = FakeClient([resp([], "refusal")])
    assert chat(db_session, c, "q", *USER, MONDAY).reply == "這個問題我沒辦法回答。"


def test_chat_api_error_is_unavailable(db_session):
    with pytest.raises(ChatUnavailable):
        chat(db_session, FakeClient([connection_error()]), "q", *USER, MONDAY)


def test_chat_empty_text_is_unavailable(db_session):
    with pytest.raises(ChatUnavailable):
        chat(db_session, FakeClient([resp([thinking()], "max_tokens")]), "q", *USER, MONDAY)


@pytest.mark.parametrize("blocks", [
    [text("我幫你查一下附近的收運點。"), tool_use("t1", "nearby_stops", {})],  # cut while asking for a tool
    [text("垃圾車預計 19:0")],                                                  # cut mid-answer
])
def test_chat_truncated_reply_is_unavailable(db_session, blocks):
    with pytest.raises(ChatUnavailable):
        chat(db_session, FakeClient([resp(blocks, "max_tokens")]), "q", *USER, MONDAY)


def test_chat_log_has_counts_but_no_question_or_location(db_session, add_stop, matrix, caplog):
    add_stop(1, slots=EVENING)
    c = FakeClient([resp([tool_use("t1", "recommend_stops", {})], "tool_use"), resp([text("答案內容")], "end_turn")])
    with caplog.at_level(logging.INFO, logger="garbagego.chat"):
        chat(db_session, c, "我家在秘密路3號", *USER, MONDAY)
    log = caplog.text
    assert "calls=2" in log and "recommend_stops" in log
    assert "秘密路" not in log and "答案內容" not in log and str(USER[0]) not in log


def test_chat_sends_history_before_the_question(db_session):
    c = FakeClient([resp([text("好")], "end_turn")])
    history = [ChatTurn(question="晚上 7 點要倒垃圾", reply="你是 19:00 出發，還是 19:00 前要倒完？")]
    chat(db_session, c, "出發", *USER, MONDAY, history)
    sent = c.calls[0]["messages"]
    assert sent[0] == {"role": "user", "content": "晚上 7 點要倒垃圾"}
    assert sent[1] == {"role": "assistant", "content": "你是 19:00 出發，還是 19:00 前要倒完？"}
    assert sent[2]["role"] == "user" and sent[2]["content"].endswith("出發")
    assert "現在時間" in sent[2]["content"] and "現在時間" not in sent[0]["content"]


def test_chat_log_leaves_out_history(db_session, caplog):
    c = FakeClient([resp([text("好")], "end_turn")])
    with caplog.at_level(logging.INFO, logger="garbagego.chat"):
        chat(db_session, c, "出發", *USER, MONDAY, [ChatTurn(question="我家在秘密路3號", reply="舊回答內容")])
    assert "秘密路" not in caplog.text and "舊回答內容" not in caplog.text


def test_system_prompt_explains_maybe_passed():
    assert "maybe_passed" in SYSTEM_PROMPT


def test_system_prompt_explains_day_schedule():
    for word in ("day_schedule", "推測", "seen", "none", "gps_stale"):
        assert word in SYSTEM_PROMPT


def test_system_prompt_asks_back_on_ambiguous_time():
    for word in ("depart", "deadline", "出發去倒", "前要倒完", "不要呼叫工具"):
        assert word in SYSTEM_PROMPT


def test_system_prompt_ask_back_is_today_only():
    assert "只限今天" in SYSTEM_PROMPT


def test_system_prompt_only_answers_for_current_location():
    for word in ("只能查使用者現在的位置", "不要拿現在位置的結果回答"):
        assert word in SYSTEM_PROMPT


def test_system_prompt_limits_offers_and_follow_ups():
    for word in ("工具做不到", "跟工具結果不一樣"):
        assert word in SYSTEM_PROMPT


def test_system_prompt_reads_history_but_requeries_numbers():
    for word in ("最近幾輪", "這一輪重新用工具查", "不要沿用前面回答裡的數字"):
        assert word in SYSTEM_PROMPT
    for gone in ("看不到上一句", "記住之前的對話"):
        assert gone not in SYSTEM_PROMPT


def test_system_prompt_sends_recycling_questions_to_nearby_stops():
    # Without this rule Claude read the tool descriptions as "general waste only" and refused (2026-12-19).
    for word in ("資源回收", "nearby_stops", "recycle", "表定時段", "不要說成資源回收車幾點到"):
        assert word in SYSTEM_PROMPT


def test_system_prompt_asks_for_plain_text():
    # The App shows the reply as plain text, so Markdown marks would show up as raw ** and |.
    for word in ("純文字", "不要用 Markdown", "**", "表格"):
        assert word in SYSTEM_PROMPT


def test_system_prompt_insists_on_traditional_chinese():
    # Asked for bold, Claude explained why it couldn't in Simplified Chinese (2026-12-19).
    for word in ("繁體中文", "每一句", "不要出現簡體字", "不用解釋為什麼不能用"):
        assert word in SYSTEM_PROMPT


def test_chat_reply_drops_markdown_marks(db_session):
    # Claude still wrote **bold** now and then despite the prompt (2026-12-19), and the App shows it raw.
    reply = "**大勇街18號對面**這一站\n## 結論\n- 用 `nearby_stops` 查\n#3 號"
    c = FakeClient([resp([text(reply)], "end_turn")])
    assert chat(db_session, c, "q", *USER, MONDAY).reply == "大勇街18號對面這一站\n結論\n- 用 nearby_stops 查\n#3 號"


def test_chat_reply_turns_simplified_into_traditional(db_session):
    # Claude still opened with a Simplified sentence despite the prompt (live site, 2026-12-22).
    # 中興里 must survive: converting the whole text would make it 中興裡, a wrong address.
    c = FakeClient([resp([text("从 19:00 出发，建议去公益路110號（西區中興里）。车几点来？")], "end_turn")])
    assert chat(db_session, c, "q", *USER, MONDAY).reply == "從 19:00 出發，建議去公益路110號（西區中興里）。車幾點來？"


def test_chat_reply_keeps_traditional_text_as_is(db_session):
    # These characters are also the Simplified form of others (裡、後、臺、隻、乾、麵).
    reply = "台中市后里區天后宮、中興里，走 1.2 公里；只有一站，若干時段，放在茶几上，面對公園"
    c = FakeClient([resp([text(reply)], "end_turn")])
    assert chat(db_session, c, "q", *USER, MONDAY).reply == reply


def test_system_prompt_leads_with_the_primary_stop():
    # The App's title and buttons point at primary; Claude once led with an alternative instead (2026-12-19).
    for word in ("primary", "標題和按鈕", "alternatives", "備案", "不要自己下"):
        assert word in SYSTEM_PROMPT
    # A sample line "不想等那麼久，也可以去某某" made Claude call a later truck "earlier" (2026-12-19).
    assert "不想等那麼久" not in SYSTEM_PROMPT


def test_system_prompt_says_feasibility_is_walking_only():
    for word in ("以走路計算", "早 3 分鐘", "騎車", "開車"):
        assert word in SYSTEM_PROMPT


def test_system_prompt_forbids_inventing_departure_times():
    for word in ("不要自己建議出發時間", "最晚", "沒有確定趕得上的車"):
        assert word in SYSTEM_PROMPT
    assert "今天這附近沒有趕得上的車" not in SYSTEM_PROMPT


def test_system_prompt_forbids_vague_advice_when_nothing_fits():
    # With nothing in time Claude said 「你可以試著在更早的時間出門，或改去別處」 (2026-12-19).
    for word in ("不要給空泛的建議", "早點出門", "改去別處"):
        assert word in SYSTEM_PROMPT


def test_system_prompt_keeps_tool_talk_out_of_replies():
    # Claude echoed the prompt's wording back as 「備案有兩個，依工具結果列出」 (2026-12-19).
    assert "不要提到「工具」" in SYSTEM_PROMPT
    assert "照工具結果說" not in SYSTEM_PROMPT
