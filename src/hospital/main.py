import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, APIRouter, Depends
from .database import init_db_and_seed, seed_db, drop_db

# --- 1. NEW LIFESPAN MANAGER ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    # This runs BEFORE the server starts
    print("[*] Starting Hospital Server...")
    init_db_and_seed()
    yield
    # This runs AFTER the server stops (cleanup could go here)

# --- 2. PASS IT TO FASTAPI ---
app = FastAPI(title="Hospital Secure Server", lifespan=lifespan)

@app.get("/")
def health_check():
    return {"status": "healthy", "service": "Hospital API"}

# --- DEV ROUTER SETUP ---
dev_router = APIRouter(prefix="/api/dev", tags=["Development"])

def verify_dev_mode():
    if os.getenv("ENV", "dev").lower() == "production":
        raise HTTPException(status_code=403, detail="Dev endpoints disabled in production.")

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