"""Tools Claude may call in /chat (docs/specs/2026-12-08-chat-design.md §5).

Tool inputs never carry the user's location or time: the backend fills them in, so Claude cannot make them up.
"""
import re
from datetime import date, datetime, time, timedelta

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, ValidationError
from sqlalchemy.orm import Session

from app.api.schemas import WasteKind
from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.modules.eta import service as eta_service
from app.modules.gis import service as gis
from app.modules.recommendation import service as recommendation

NEARBY_LIMIT = 10
_HHMM = re.compile(r"(\d{1,2}):(\d{2})")
_YMD = re.compile(r"\d{4}-\d{2}-\d{2}")
DAY_HOLIDAY_MESSAGE = "那天是國定假日，停止沿街收運，請查環保局國定假日定點班表"
DAY_NO_STOPS_MESSAGE = "附近 {radius_m} 公尺內那天沒有收一般垃圾的點。"

TOOLS: list[dict] = [
    {
        "name": "recommend_stops",
        "description": (
            "推薦使用者現在要走去哪個收運點倒一般垃圾：回傳 1 個主推薦和最多 2 個備案，"
            "每個附步行時間、垃圾車預計抵達時間（ETA）、資料來源與風險。"
            "使用者問「去哪裡倒」「來不來得及」時用這個。使用者說今天幾點才出發時填 depart。"
            "使用者的位置和現在時間由系統自動帶入，不用提供。"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "deadline": {
                    "type": "string",
                    "description": "使用者說今天最晚幾點前要倒完時才填，24 小時制 HH:MM，例如 19:30。",
                },
                "depart": {
                    "type": "string",
                    "description": "使用者說今天幾點才出發（幾點才有空、幾點才出門）時才填，24 小時制 HH:MM，例如 19:00。",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "nearby_stops",
        "description": (
            "列出使用者附近的收運點（直線距離由近到遠，最多 10 個）。"
            "每個點的 today_slots 是今天的表定時段，kind 是 general（一般垃圾）或 recycle（資源回收）；"
            "eta 是垃圾車預計抵達時間（ETA）。"
            "使用者問「附近有哪些點」、某個地址的車幾點到，或今天附近哪些點收資源回收時用這個。"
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
    {
        "name": "day_schedule",
        "description": (
            "查附近收運點在某一天幾點收一般垃圾（直線距離由近到遠，最多 10 個）。"
            "使用者問今天以外的日子（例如「昨天」「上週二」「明天」），或問「今天車來過了嗎、幾點來的」時用這個。"
            "每個點附 arrival：source 是 actual（GPS 紀錄）、estimated（推測）、seen（今天看到經過，可能再來）"
            "或 none（今天到現在還沒有紀錄）。使用者的位置由系統自動帶入，不用提供。"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "date": {
                    "type": "string",
                    "description": "要查的臺北日期，YYYY-MM-DD。用訊息開頭的「現在時間」換算「昨天」「明天」這類說法。",
                },
                "radius_m": {
                    "type": "integer", "minimum": 100, "maximum": 1000,
                    "description": "搜尋半徑（公尺），預設 500。",
                },
            },
            "required": ["date"],
            "additionalProperties": False,
        },
    },
]


class ToolError(Exception):
    """Bad tool call. The message goes back to Claude so it can fix the call."""


class _RecommendArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deadline: StrictStr | None = None
    depart: StrictStr | None = None


class _NearbyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    radius_m: StrictInt = Field(default=500, ge=100, le=1000)


class _DayScheduleArgs(_NearbyArgs):
    date: StrictStr


def parse_day(text: str, at: datetime) -> date:
    """'YYYY-MM-DD' between day_schedule_earliest and at's Taipei date + day_schedule_future_days."""
    s = get_settings()
    earliest = s.day_schedule_earliest
    latest = at.astimezone(TAIPEI).date() + timedelta(days=s.day_schedule_future_days)
    try:
        # fullmatch first: date.fromisoformat also takes '20261208' and other ISO forms.
        day = date.fromisoformat(text) if _YMD.fullmatch(text) else None
    except ValueError:
        day = None
    if day is None or not earliest <= day <= latest:
        raise ToolError(f"date 不能用：{text!r}。請用 YYYY-MM-DD，可查 {earliest} 到 {latest}。")
    return day


def parse_hhmm(text: str, at: datetime, field: str) -> datetime:
    """'HH:MM' on the Taipei day of `at`. field names the tool input in the error."""
    m = _HHMM.fullmatch(text.strip())
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ToolError(f"{field} 格式錯誤：{text!r}，請用 24 小時制 HH:MM，例如 19:30。")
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
        deadline = parse_hhmm(a.deadline, at, "deadline") if a.deadline is not None else None
        depart = parse_hhmm(a.depart, at, "depart") if a.depart is not None else None
        return recommendation.recommend(session, lat, lon, at, deadline, depart=depart).model_dump(mode="json")
    if name == "nearby_stops":
        a = _args(_NearbyArgs, args)
        stops = gis.find_nearby_stops(session, lat=lat, lon=lon, radius_m=a.radius_m, at=at)[:NEARBY_LIMIT]
        etas = eta_service.estimate_many(session, [s.id for s in stops], at)
        return {"stops": [
            {"stop": s.model_dump(mode="json"),
             "eta": etas[s.id].model_dump(mode="json") if s.id in etas else None}
            for s in stops
        ]}
    if name == "day_schedule":
        a = _args(_DayScheduleArgs, args)
        return _day_schedule(session, parse_day(a.date, at), a.radius_m, lat, lon, at)
    raise ToolError(f"沒有這個工具：{name}")


def _day_schedule(session: Session, day: date, radius_m: int, lat: float, lon: float, at: datetime) -> dict:
    """Nearest stops collecting general waste on `day`, each with its DayArrival (spec §4.2-4.3).
    Today also reports the newest GPS time, so `none` can be told apart from a stopped worker."""
    relation = eta_service.day_relation(day, at)
    latest = stale = None
    if relation == "today":
        latest = eta_service.latest_gps_at(session, at)
        stale = latest is None or at - latest > timedelta(minutes=get_settings().live_gps_max_age_min)
    out = {"date": day.isoformat(), "weekday": day.isoweekday(), "relation": relation, "message": None,
           "latest_gps_at": latest.isoformat() if latest else None, "gps_stale": stale, "stops": []}
    if day in get_settings().national_holidays:
        return out | {"message": DAY_HOLIDAY_MESSAGE}
    nearby = gis.find_nearby_stops(session, lat=lat, lon=lon, radius_m=radius_m,
                                   at=datetime.combine(day, time(0), TAIPEI), limit=None)
    stops = [s for s in nearby if any(t.kind is WasteKind.general for t in s.today_slots)][:NEARBY_LIMIT]
    arrivals = eta_service.day_arrivals(session, [s.id for s in stops], day, at)
    out["stops"] = [{"stop": s.model_dump(mode="json"), "arrival": arrivals[s.id].model_dump(mode="json")}
                    for s in stops if s.id in arrivals]
    if not out["stops"]:
        out["message"] = DAY_NO_STOPS_MESSAGE.format(radius_m=radius_m)
    return out
