# src/config.py
import os
from pathlib import Path

# --- DATABASE ---
#   Dev  : use a local SQLite file. 
#   Prod : point to a secure Postgres/MySQL instance.
DB_PATH = os.getenv("DB_PATH", os.path.join(os.path.dirname(__file__), "../../data/hospital.db")) #! INSIDE ./data !!!
SEED_FILE_PATH = os.path.join(os.path.dirname(__file__), "../../data/seed.json")


# --- JWT / AUTHENTICATION ---
#   Prod : store inside a .env (we store it here so the app runs easily as a PoC).
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "super_secret_poc_key_do_not_use_in_prod")
if os.getenv("JWT_SECRET_FILE"):
    JWT_SECRET_KEY = Path(os.environ["JWT_SECRET_FILE"]).read_text().strip()
    if not JWT_SECRET_KEY:
        raise ValueError("The JWT secret file is empty.")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 15))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", 7))


# ----- Rate Limiting----
# ACCOUNT THROTTLE  (used in /login — SR-C1)
LOGIN_FAILURE_WINDOW_MINUTES = int(os.getenv("LOGIN_FAILURE_WINDOW_MINUTES", 15)) # used in /login
LOGIN_FAILURE_THRESHOLD = int(os.getenv("LOGIN_FAILURE_THRESHOLD", 5))            # used in /login

# RATE LIMITING  (used now — SR-E1)
RATE_LIMIT_LOGIN_PER_IP = int(os.getenv("RATE_LIMIT_LOGIN_PER_IP", 10))
RATE_LIMIT_REFRESH_PER_IP = int(os.getenv("RATE_LIMIT_REFRESH_PER_IP", 10))

# Rate limits per endpoint (per minute)
RATE_LIMIT_INGEST_PER_IP = int(os.getenv("RATE_LIMIT_INGEST_PER_IP", 120))
RATE_LIMIT_INGEST_PER_SENSOR = int(os.getenv("RATE_LIMIT_INGEST_PER_SENSOR", 20))
RATE_LIMIT_DOCTOR_PER_IP = int(os.getenv("RATE_LIMIT_DOCTOR_PER_IP", 60))
RATE_LIMIT_RESEARCHER_PER_IP = int(os.getenv("RATE_LIMIT_RESEARCHER_PER_IP", 30))


# Ingest
RATE_LIMIT_INGEST_PER_IP = int(os.getenv("RATE_LIMIT_INGEST_PER_IP", 120)) # 120 req/min per IP
RATE_LIMIT_INGEST_PER_SENSOR = int(os.getenv("RATE_LIMIT_INGEST_PER_SENSOR", 20)) # 20 req/min per sensor


# --- Redis ----
#   Dev, "memory://" uses RAM. 
#   Prod, use "redis://localhost:6379".
REDIS_URL = os.getenv("REDIS_URL", "memory://")

# --- DATA INGESTION (Sensor Encryption) ---
#   Must match the key used by the sensor/smartphone. 
INGEST_SHARED_SECRET_KEY = bytes.fromhex(os.getenv("INGEST_SHARED_SECRET_KEY", "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"))
