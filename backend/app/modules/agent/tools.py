"""Tools Claude may call in /chat (docs/specs/2026-12-08-chat-design.md §5).

Tool inputs never carry the user's location or time: the backend fills them in, so Claude cannot make them up.
"""
import re
from datetime import datetime, time

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, ValidationError
from sqlalchemy.orm import Session

from app.core.clock import TAIPEI
from app.modules.eta import service as eta_service
from app.modules.gis import service as gis
from app.modules.recommendation import service as recommendation

NEARBY_LIMIT = 10
_HHMM = re.compile(r"(\d{1,2}):(\d{2})")

TOOLS: list[dict] = [
    {
        "name": "recommend_stops",
        "description": (
            "推薦使用者現在要走去哪個收運點倒一般垃圾：回傳 1 個主推薦和最多 2 個備案，"
            "每個附步行時間、垃圾車預計抵達時間（ETA）、資料來源與風險。"
            "使用者問「去哪裡倒」「來不來得及」時用這個。使用者的位置和現在時間由系統自動帶入，不用提供。"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "deadline": {
                    "type": "string",
                    "description": "使用者說今天最晚幾點前要倒完時才填，24 小時制 HH:MM，例如 19:30。",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "nearby_stops",
        "description": (
            "列出使用者附近今天收一般垃圾的收運點（直線距離由近到遠，最多 10 個），"
            "每個附垃圾車預計抵達時間（ETA）。使用者問「附近有哪些點」或某個地址的車幾點到時用這個。"
            "使用者的位置和現在時間由系統自動帶入，不用提供。"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "radius_m": {
                    "type": "integer", "minimum": 100, "maximum": 1000,
                    "description": "搜尋半徑（公尺），預設 500。",
                },
            },
            "additionalProperties": False,
        },
    },
]


class ToolError(Exception):
    """Bad tool call. The message goes back to Claude so it can fix the call."""


class _RecommendArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deadline: StrictStr | None = None


class _NearbyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    radius_m: StrictInt = Field(default=500, ge=100, le=1000)


def parse_deadline(text: str, at: datetime) -> datetime:
    """'HH:MM' on the Taipei day of `at`."""
    m = _HHMM.fullmatch(text.strip())
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ToolError(f"deadline 格式錯誤：{text!r}，請用 24 小時制 HH:MM，例如 19:30。")
    return datetime.combine(at.astimezone(TAIPEI).date(), time(int(m[1]), int(m[2])), TAIPEI)


def strip_coords(data):
    """Copy of data without any 'lat' / 'lon' keys, at any depth."""
    if isinstance(data, dict):
        return {k: strip_coords(v) for k, v in data.items() if k not in ("lat", "lon")}
    if isinstance(data, list):
        return [strip_coords(v) for v in data]
    return data


def _args(model: type[BaseModel], args: dict) -> BaseModel:
    try:
        return model.model_validate(args)
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
        raise ToolError(f"參數錯誤：{problems}") from None


def run_tool(session: Session, name: str, args: dict, lat: float, lon: float, at: datetime) -> dict:
    """Run one tool with the user's location and time filled in. Returns JSON-ready data, coordinates included."""
    if name == "recommend_stops":
        a = _args(_RecommendArgs, args)
        deadline = parse_deadline(a.deadline, at) if a.deadline is not None else None
        return recommendation.recommend(session, lat, lon, at, deadline).model_dump(mode="json")
    if name == "nearby_stops":
        a = _args(_NearbyArgs, args)
        stops = gis.find_nearby_stops(session, lat=lat, lon=lon, radius_m=a.radius_m, at=at)[:NEARBY_LIMIT]
        etas = eta_service.estimate_many(session, [s.id for s in stops], at)
        return {"stops": [
            {"stop": s.model_dump(mode="json"),
             "eta": etas[s.id].model_dump(mode="json") if s.id in etas else None}
            for s in stops
        ]}
    raise ToolError(f"沒有這個工具：{name}")
