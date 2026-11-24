# src/hospital/ingest_app.py
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from .database import init_db_and_seed
from .routes import ingest
from .security.rate_limit import register_rate_limiting

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure tables exist, but don't drop data
    init_db_and_seed()
    yield

app = FastAPI(title="Hospital Edge Ingest Server", lifespan=lifespan)

# Apply rate limiting infrastructure
register_rate_limiting(app)

# Mount the ingest router
app.include_router(ingest.router)

@app.get("/")
def health_check():
    return {"status": "healthy", "service": "Hospital Ingest API"}