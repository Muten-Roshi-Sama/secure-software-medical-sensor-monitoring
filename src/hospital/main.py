# /hospital/main.py
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, APIRouter
from .database import init_db_and_seed, drop_db, seed_db
from .routes import auth, doctor, patient, researcher
from .rate_limit import register_rate_limiting


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db_and_seed()
    yield


# --------------------------------------------------------------
app = FastAPI(title="Hospital Secure Server", lifespan=lifespan)

register_rate_limiting(app)          # register redis rate limiting, the routes below implement it.

app.include_router(auth.router)
app.include_router(doctor.router)
app.include_router(patient.router)
app.include_router(researcher.router)

# ================== Dev Router ============================
@app.get("/")
def health_check():
    return {"status": "healthy", "service": "Hospital API"}


dev_router = APIRouter(prefix="/api/dev", tags=["Development"])
def verify_dev_mode():
    if os.getenv("ENV", "dev").lower() == "production":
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


# Log chain verification
from .audit import verify_log_chain
@dev_router.get("/audit/verify")
def dev_audit_verify():
    ok, message = verify_log_chain()
    return {"ok": ok, "message": message}


    

app.include_router(dev_router)