from fastapi import APIRouter

from app.api.schemas import LatQuery, LonQuery, WalkRoute
from app.modules.gis import service as gis

router = APIRouter(prefix="/routes", tags=["routes"])


@router.get("/walk", response_model=WalkRoute)
def walk(from_lat: LatQuery, from_lon: LonQuery, to_lat: LatQuery, to_lon: LonQuery):
    return gis.walk_route(from_lat, from_lon, to_lat, to_lon)
