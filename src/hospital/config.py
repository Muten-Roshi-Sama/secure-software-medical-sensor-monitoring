import os

# Vass's limits, kept separate from database and transport settings.
LOGIN_FAILURE_WINDOW_MINUTES = int(os.getenv("LOGIN_FAILURE_WINDOW_MINUTES", 15))
LOGIN_FAILURE_THRESHOLD = int(os.getenv("LOGIN_FAILURE_THRESHOLD", 5))
RATE_LIMIT_LOGIN_PER_IP = int(os.getenv("RATE_LIMIT_LOGIN_PER_IP", 10))
RATE_LIMIT_REFRESH_PER_IP = int(os.getenv("RATE_LIMIT_REFRESH_PER_IP", 10))
RATE_LIMIT_DOCTOR_PER_IP = int(os.getenv("RATE_LIMIT_DOCTOR_PER_IP", 60))
RATE_LIMIT_RESEARCHER_PER_IP = int(os.getenv("RATE_LIMIT_RESEARCHER_PER_IP", 30))
RATE_LIMIT_INGEST_PER_IP = int(os.getenv("RATE_LIMIT_INGEST_PER_IP", 60))

# No Redis server is needed for the single-process demo.
REDIS_URL = os.getenv("REDIS_URL", "memory://")
