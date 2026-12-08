from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.schemas import RecommendationRequest, RecommendationResponse
from app.core.clock import resolve_at
from app.db.session import get_session
from app.modules.recommendation import service

router = APIRouter(tags=["recommendations"])


@router.post("/recommendations", response_model=RecommendationResponse)
def recommend(req: RecommendationRequest, session: Session = Depends(get_session)):
    # req.deadline is already Taipei time (TaipeiDatetime); resolve_at would turn None into "now".
    return service.recommend(session, req.lat, req.lon, resolve_at(req.at), req.deadline, req.radius_m)
