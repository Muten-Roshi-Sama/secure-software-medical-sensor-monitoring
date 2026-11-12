from fastapi import FastAPI, Request
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlmodel import Session

from .audit import log_action
from .config import REDIS_URL
from .database import engine


limiter = Limiter(
    key_func=get_remote_address,
    headers_enabled=True,
    storage_uri=REDIS_URL,
    strategy="fixed-window",
    key_style="endpoint",  # Different patient IDs share one endpoint budget.
)


def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    """Log the denial before returning SlowAPI's 429 and Retry-After."""
    with Session(engine) as session:
        log_action(
            session,
            actor_username=f"ip:{get_remote_address(request)}",
            action="rate_limit",
            result="denied",
            details=f"path={request.url.path}, limit={exc.detail}",
        )
    return _rate_limit_exceeded_handler(request, exc)


def register_rate_limiting(app: FastAPI) -> None:
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_handler)
