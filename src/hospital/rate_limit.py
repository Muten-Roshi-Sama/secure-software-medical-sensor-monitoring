# src/hospital/rate_limit.py
import os
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from fastapi import FastAPI

# Redis URL from env; fall back to in-memory for tests/dev
REDIS_URL = os.getenv("REDIS_URL", "memory://")

limiter = Limiter(
    key_func=get_remote_address,   # default: IP-based
    headers_enabled=True,          # adds X-RateLimit-* headers to responses
    storage_uri=REDIS_URL,
)

def register_rate_limiting(app: FastAPI) -> None:
    """Attach the limiter and its 429 handler to the app."""
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)