# /hospital/main.py
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, APIRouter
from fastapi.responses import JSONResponse
from src.common.http_limits import BodyLimitMiddleware
from src.common.settings import ConfigurationError
from .database import init_db_and_seed, drop_db, seed_db
from .routes import auth, doctor, patient, researcher, ingest
from .storage import StorageIntegrityError

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db_and_seed()
    yield


# --------------------------------------------------------------
app = FastAPI(title="Hospital Secure Server", lifespan=lifespan)
app.add_middleware(BodyLimitMiddleware, max_body_bytes=16384)

app.include_router(auth.router)
app.include_router(doctor.router)
app.include_router(patient.router)
app.include_router(researcher.router)
app.include_router(ingest.router)


@app.exception_handler(StorageIntegrityError)
async def storage_integrity_error(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "Stored measurement integrity check failed."})


@app.exception_handler(ConfigurationError)
async def configuration_error(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "Hospital configuration is unavailable."})

# ================== Dev Router ============================
@app.get("/")
def health_check():
    return {"status": "healthy", "service": "Hospital API"}


dev_router = APIRouter(prefix="/api/dev", tags=["Development"])
def verify_dev_mode():
    if os.getenv("ENABLE_DEV_ENDPOINTS") != "1" or os.getenv("ENV", "production").lower() == "production":
        raise HTTPException(status_code=403, detail="Dev endpoints disabled.")
dev_router.dependencies.append(Depends(verify_dev_mode))

@dev_router.post("/seed")
def dev_seed_database():
    seed_db()
    return {"message": "Database seeded successfully (or already contained data)."}

@dev_router.delete("/delete")
def dev_delete_database():
    drop_db()
    return {"message": "Database deleted (all tables dropped)."}

@dev_router.post("/reset")
def dev_reset_database():
    drop_db()
    seed_db()
    return {"message": "Database reset (dropped and re-seeded)."}

app.include_router(dev_router)
