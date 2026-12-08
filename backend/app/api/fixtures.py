"""Week-1 fake data so the Android app could start before the real modules existed.

Only /chat is still fake (the text says 假資料). Replace it when the agent module lands (owners: TBD).
"""

from datetime import datetime

from app.api.schemas import ChatResponse

FAKE_NOTE = "[假資料] "


def chat(at: datetime) -> ChatResponse:
    return ChatResponse(reply=FAKE_NOTE + "這是第 1 週的固定回答，之後會換成真的 AI 助理。", tool_results=[], at=at)
