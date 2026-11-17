# src/hospital/rate_limit.py
import os  # stdlib

# libs
from fastapi import FastAPI, Request
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlmodel import Session

# db
from ..database import engine

# security
from .audit import log_action

# config
from src.hospital.config import REDIS_URL




limiter = Limiter(
    key_func=get_remote_address,
    headers_enabled=True,
    storage_uri=REDIS_URL,
)

async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    """Log the rate-limit violation before returning 429."""
    with Session(engine) as session:
        log_action(
            session,
            actor=None,
            actor_username=f"ip:{get_remote_address(request)}",
            action="rate_limit",
            result="denied",
            details=f"path={request.url.path}, limit={exc.detail}",
        )
        session.commit()
    return _rate_limit_exceeded_handler(request, exc)

def register_rate_limiting(app: FastAPI) -> None:
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_handler)