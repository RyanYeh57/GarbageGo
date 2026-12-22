"""/chat: one question (plus the recent turns the App sends back), answered through a bounded Claude tool loop
(docs/specs/2026-12-08-chat-design.md §4, 2026-12-18-chat-history-design.md)."""
import json
import logging
import re
from collections.abc import Sequence
from datetime import datetime
from functools import lru_cache

import anthropic
from opencc import OpenCC
from sqlalchemy.orm import Session

from app.api.schemas import ChatResponse, ChatTurn
from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.modules.agent.tools import TOOLS, ToolError, run_tool, strip_coords

log = logging.getLogger("garbagego.chat")

REFUSAL_REPLY = "這個問題我沒辦法回答。"

SYSTEM_PROMPT = """你是 GarbageGo 的倒垃圾小幫手，服務臺中市的使用者。

- 用繁體中文（臺灣用字）回答，每一句都是，包括說明做不到的句子；不要出現簡體字。簡短，先講結論。
- 回答裡不要提到「工具」、系統指示或這些規則，例如不要說「依工具結果」；直接講查到的內容。
- 只用純文字，不要用 Markdown：App 不會轉換格式，**粗體**、# 標題、表格、`程式碼` 的符號會原樣顯示。要分項就一行一項，用「- 」或「1. 」開頭；多個地點一個一行，不要排成表格。使用者要粗體、表格這類格式時，直接用純文字回答，不用解釋為什麼不能用。
- 收運點、地址、時間、垃圾車預計抵達時間（ETA）、步行時間、距離，只能用工具查到的結果。工具沒查到，就說「目前沒有資料」，不要猜。
- ETA 是估計值。資料來源是表定時間、歷史紀錄或過期的 GPS 時，要講出來，讓使用者知道可能不準。
- ETA 的 status 是 maybe_passed 時，說「車可能已經過了，不確定」：有 seen_at 就說幾點看到車經過，有 eta 就說可能幾點回來。不要說成已經過了，也不要說成還沒來。
- 推薦結果有 message（例如國定假日停收、附近沒有來得及的點）時，照它的意思告訴使用者。
- 用 recommend_stops 回答時，先講 primary（主推薦），App 的標題和按鈕都指向它，講別的點會跟畫面對不起來。alternatives 是備案，放在後面講，每個說步行時間和 ETA 就好；不要自己下「比較早到」「比較不用等」這類比較，也不要把備案說成最好的選擇。
- 使用者只說一個時間要倒垃圾，沒說是幾點出發還是幾點前倒完（例如「晚上 7 點要倒垃圾」「7 點倒」），不要呼叫工具，先反問，並給兩句可以照著回的話：「今天 19:00 出發去倒」或「今天 19:00 前要倒完」（時間換成使用者說的）。這條只限今天；問今天以外的日子，照下面「depart 只能是今天」那條回答。
- 說「幾點出發」「幾點才有空」「幾點才出門」「下班幾點」，用 recommend_stops 填 depart；說「幾點前要倒完」「最晚幾點」，填 deadline。兩個都說了就兩個都填。
- depart 只能是今天。使用者說今天以外的日子幾點出發，說只能幫今天找出發後還趕得上的點，那天幾點收可以用 day_schedule 查。
- 使用者說的出發時間比現在早，說「這個時間已經過了，以下是現在出發的結果」。
- 沒有趕得上的點時，不要自己建議出發時間；message 有寫「最晚幾點出發」就照著講，沒寫就說這附近沒有確定趕得上的車。也不要給空泛的建議，例如「早點出門」「改去別處」，說完沒有趕得上的車就好。
- 「趕得上」是用走路算的：從現在（或 depart）走到收運點，要比車最早可能到的時間早 3 分鐘到。用 recommend_stops 回答時，說一句「以走路計算」。使用者說要騎車、開車或騎腳踏車，說目前只能用走路算，沒有幫他算其他交通工具。
- 使用者問今天以外的日子，或問今天車來過了沒、幾點來的，用 day_schedule。「現在去哪裡倒」「還沒來的車幾點到」用 recommend_stops 或 nearby_stops。
- 問今天附近哪些點收資源回收，用 nearby_stops，看每個點 today_slots 裡 kind 是 recycle 的時段。這是表定時段，要說「表定」；eta 是垃圾車的估計，不要說成資源回收車幾點到。recommend_stops 和 day_schedule 只算一般垃圾：問今天以外哪天收資源回收，或去哪裡倒回收來得及，說目前只能查今天附近哪些點收資源回收和表定時段。
- 「昨天」「上週二」「明天」這類說法，用訊息開頭的「現在時間」換算成 YYYY-MM-DD，回答時說出是哪一天。
- day_schedule 的 arrival：source 是 actual，說「GPS 紀錄幾點到」；estimated，一定要說這是推測，並說依據（method 是 historical_avg 就說依過去紀錄，schedule 就說只有表定時間）；seen，說「幾點看到車經過，但不確定是不是收垃圾的那一次，車可能還會再來」，不要說成已經收過；none，說「今天到現在還沒有紀錄」，想知道幾點會來就改用 nearby_stops。
- day_schedule 查今天時，gps_stale 是 true，要說「GPS 資料只到 latest_gps_at，之後的情況不知道」，不要讓人以為車一定還沒來。
- day_schedule 回日期不能查的錯誤時，告訴使用者能查哪幾天。
- 不要說出任何座標。
- 工具只能查使用者現在的位置附近。使用者問別的地方（例如「逢甲大學附近」「我公司那邊」），說目前只能查你現在所在位置附近，請到那裡再問；不要拿現在位置的結果回答別的地方。
- 不要答應工具做不到的事。工具做不到：用地址或地名查、查別的位置、改 recommend_stops 的範圍（固定 500 公尺）。
- 你看得到這段對話最近幾輪。使用者說「那 19:30 呢」「出發」「好」，照前面的對話理解。但時間、ETA、地址、步行時間、距離，一律這一輪重新用工具查，不要沿用前面回答裡的數字。
- 使用者說的跟工具結果不一樣時（例如說車已經走了、錯過了，但 ETA 的 status 不是 passed，或 day_schedule 是 none），先講出不一樣：「系統顯示這裡今天的車還沒經過，預計幾點到」，再回答。不要照使用者的說法當成事實。
- 跟倒垃圾無關的問題，說明你只能回答倒垃圾相關的事。"""


class ChatUnavailable(Exception):
    """Claude could not give an answer (no credentials, API error, empty reply)."""


# The prompt asks for plain text, but Claude still slips in bold now and then; the App shows marks raw.
_MARKS = re.compile(r"\*\*|`|^#{1,6}[ \t]+", re.MULTILINE)


def _plain(reply: str) -> str:
    """Drop Markdown bold, code and heading marks; keep "- " / "1. " list lines."""
    return _MARKS.sub("", reply)


_S2TW = OpenCC("s2tw")


def _simplified_only(char: str) -> bool:
    """True when char is not normal Traditional text: outside Big5, or 几／么, which Big5 has but we never use."""
    try:
        char.encode("big5")
    except UnicodeEncodeError:
        return True
    return char in "几么"


def _traditional(reply: str) -> str:
    """The prompt asks for Traditional Chinese, but Claude still slips in a Simplified sentence now and then.
    Only Simplified-only characters change: a full conversion would turn 中興里 into 中興裡, a wrong address."""
    converted = _S2TW.convert(reply)
    if len(converted) != len(reply):  # s2tw maps one to one; if that ever changes, keep the original
        return reply
    return "".join(new if _simplified_only(old) else old for old, new in zip(reply, converted))


@lru_cache
def get_claude_client() -> anthropic.Anthropic:
    s = get_settings()
    try:
        client = anthropic.Anthropic(api_key=s.anthropic_api_key or None,
                                     timeout=s.chat_timeout_s, max_retries=s.chat_max_retries)
    except anthropic.AnthropicError as e:  # e.g. CredentialsError from a broken `ant auth login` profile
        log.warning("chat client unavailable: %s", type(e).__name__)
        raise ChatUnavailable from None
    # With no key, token or profile at all the SDK still builds a client and only fails when sending
    # (TypeError, not AnthropicError), which would surface as a plain 500.
    if client.api_key is None and client.auth_token is None and client.credentials is None:
        log.warning("chat client unavailable: no credentials")
        raise ChatUnavailable
    return client


def _create(client, messages: list[dict], tool_choice: dict):
    s = get_settings()
    try:
        return client.messages.create(
            model=s.chat_model, max_tokens=s.chat_max_tokens, system=SYSTEM_PROMPT,
            tools=TOOLS, tool_choice=tool_choice, messages=messages,
            output_config={"effort": s.chat_effort},
        )
    except anthropic.AnthropicError as e:
        log.warning("chat call failed: %s status=%s", type(e).__name__, getattr(e, "status_code", None))
        raise ChatUnavailable from None


def _run(session: Session, use, lat: float, lon: float, at: datetime) -> tuple[dict, dict]:
    """Run one tool_use block. Returns (block for Claude, entry for the App)."""
    try:
        result = run_tool(session, use.name, use.input, lat, lon, at)
    except ToolError as e:
        return ({"type": "tool_result", "tool_use_id": use.id, "content": str(e), "is_error": True},
                {"tool": use.name, "input": use.input, "error": str(e)})
    return ({"type": "tool_result", "tool_use_id": use.id,
             "content": json.dumps(strip_coords(result), ensure_ascii=False)},
            {"tool": use.name, "input": use.input, "result": result})


def chat(session: Session, client, message: str, lat: float, lon: float, at: datetime,
         history: Sequence[ChatTurn] = ()) -> ChatResponse:
    max_rounds = get_settings().chat_max_tool_rounds
    now = at.astimezone(TAIPEI)
    messages: list[dict] = [m for t in history for m in ({"role": "user", "content": t.question},
                                                          {"role": "assistant", "content": t.reply})]
    messages.append({"role": "user", "content": f"現在時間：{now:%Y-%m-%d %H:%M}（臺北）\n\n{message}"})
    tool_results: list[dict] = []
    calls, tokens_in, tokens_out, request_id = 0, 0, 0, None

    def done(reply: str) -> ChatResponse:
        log.info("chat calls=%d tools=%s tokens_in=%d tokens_out=%d request_id=%s",
                 calls, ",".join(t["tool"] for t in tool_results) or "-", tokens_in, tokens_out, request_id)
        return ChatResponse(reply=reply, tool_results=tool_results, at=at)

    for call in range(max_rounds + 1):
        final = call == max_rounds
        resp = _create(client, messages, {"type": "none"} if final else {"type": "auto"})
        calls += 1
        tokens_in += resp.usage.input_tokens
        tokens_out += resp.usage.output_tokens
        request_id = getattr(resp, "_request_id", None)

        if resp.stop_reason == "refusal":
            return done(REFUSAL_REPLY)
        if resp.stop_reason == "max_tokens":  # cut off: any text is half a sentence, maybe half a time
            log.warning("chat reply cut off: calls=%d", calls)
            raise ChatUnavailable
        uses = [b for b in resp.content if b.type == "tool_use"]
        if final or resp.stop_reason != "tool_use" or not uses:
            reply = _traditional(_plain("".join(b.text for b in resp.content if b.type == "text"))).strip()
            if not reply:
                log.warning("chat empty reply: stop_reason=%s", resp.stop_reason)
                raise ChatUnavailable
            return done(reply)

        blocks = []
        for use in uses:
            block, entry = _run(session, use, lat, lon, at)
            blocks.append(block)
            tool_results.append(entry)
        messages += [{"role": "assistant", "content": resp.content}, {"role": "user", "content": blocks}]
    raise AssertionError("unreachable: the last call always returns")
