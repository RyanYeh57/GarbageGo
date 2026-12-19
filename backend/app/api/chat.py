import time
from functools import lru_cache

import anthropic
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas import ChatRequest, ChatResponse
from app.core.clock import resolve_at
from app.core.config import get_settings
from app.core.rate_limit import RateLimiter
from app.db.session import get_session
from app.modules.agent import service as agent
from app.modules.agent.service import ChatUnavailable, get_claude_client

router = APIRouter(tags=["chat"])


@lru_cache
def get_chat_limiter() -> RateLimiter:
    return RateLimiter(limit=get_settings().chat_rate_limit_per_min)


def claude_client() -> anthropic.Anthropic:
    """get_claude_client, but a missing key becomes 503 instead of 500."""
    try:
        return get_claude_client()
    except ChatUnavailable:
        raise HTTPException(503, "chat_unavailable") from None


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, session: Session = Depends(get_session),
         client: anthropic.Anthropic = Depends(claude_client),
         limiter: RateLimiter = Depends(get_chat_limiter)):
    if not limiter.allow(time.monotonic()):
        raise HTTPException(429, "rate_limited")
    try:
        return agent.chat(session, client, req.message, req.lat, req.lon, resolve_at(req.at), req.history)
    except ChatUnavailable:
        raise HTTPException(503, "chat_unavailable") from None
