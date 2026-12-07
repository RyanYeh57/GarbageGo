from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api import fixtures
from app.api.schemas import AtQuery, EtaEstimate, ErrorResponse, LatQuery, LonQuery, StopCandidate, StopDetail
from app.core.clock import resolve_at
from app.db.session import get_session
from app.modules.gis import service as gis

router = APIRouter(prefix="/stops", tags=["stops"])

NOT_FOUND = {404: {"model": ErrorResponse, "description": "`stop_not_found`"}}


def _require_stop(stop_id: int) -> None:
    if not fixtures.has_stop(stop_id):
        raise HTTPException(status_code=404, detail="stop_not_found")


@router.get("/nearby", response_model=list[StopCandidate])
def nearby(lat: LatQuery, lon: LonQuery, radius: int = Query(500, ge=100, le=2000), at: AtQuery = None,
           session: Session = Depends(get_session)):
    return gis.find_nearby_stops(session, lat=lat, lon=lon, radius_m=radius, at=resolve_at(at))


@router.get("/{stop_id}", response_model=StopDetail, responses=NOT_FOUND)
def stop(stop_id: int, session: Session = Depends(get_session)):
    detail = gis.get_stop_detail(session, stop_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="stop_not_found")
    return detail


@router.get("/{stop_id}/eta", response_model=EtaEstimate, responses=NOT_FOUND)
def stop_eta(stop_id: int, at: AtQuery = None):
    _require_stop(stop_id)
    return fixtures.stop_eta(stop_id, resolve_at(at))
