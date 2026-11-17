# tests/hospital/conftest.py
import os

# Never reset counters in a real Redis server during tests.
os.environ["REDIS_URL"] = "memory://"

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from src.hospital.main import app
from src.hospital.database import drop_db, seed_db, engine

from src.hospital.database import Sensor, Measurement, User, AnonymMeasurement
from src.hospital.security.rate_limit import limiter


client = TestClient(app)

# --- CENTRALIZED CREDENTIALS ---
DOCTOR_SMITH = {"username": "dr_smith", "password": "password123"}
DOCTOR_HOUSE = {"username": "dr_house", "password": "password123"}
PATIENT_JOHN = {"username": "patient_john", "password": "password123"}
PATIENT_JANE = {"username": "patient_jane", "password": "password123"}
RESEARCHER_ALICE = {"username": "researcher_alice", "password": "password123"}

@pytest.fixture(scope="session", autouse=True)
def setup_database():
    """Runs once before all tests to ensure a clean DB."""
    drop_db()
    seed_db()
    
    # Add dummy data for testing
    with Session(engine) as session:

        # 1. Seed raw measurement for Doctor/Patient tests
        sensor = session.exec(select(Sensor).where(Sensor.sensor_uuid == "sensor-abc-123")).first()
        if sensor:
            session.add(Measurement(sensor_id=sensor.id, value="Heart Rate 85"))
            
        # 2. Seed anonymized measurements for Researcher tests (NEW)
        session.add(AnonymMeasurement(sensor_type="heart_rate", value="85"))
        session.add(AnonymMeasurement(sensor_type="blood_pressure", value="120/80"))
        
        # Commit all changes at once
        session.commit()
        
    yield
    drop_db()
    seed_db()

@pytest.fixture
def auth_headers():
    """Returns a function to easily get auth headers for any user."""
    def _get_headers(user_credentials):
        res = client.post("/api/auth/login", json=user_credentials)
        assert res.status_code == 200, f"Login failed for {user_credentials['username']}"
        token = res.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}
    return _get_headers

@pytest.fixture
def get_user_id():
    """Helper to fetch a user's ID by username from the DB."""
    def _get_id(username):
        with Session(engine) as session:
            user = session.exec(select(User).where(User.username == username)).first()
            return user.id
    return _get_id




@pytest.fixture(autouse=True)
def reset_rate_limiter():
    """Clear SlowAPI counters before each test to isolate them."""
    limiter.reset()
    yield
