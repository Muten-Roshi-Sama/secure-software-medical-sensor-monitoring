import pytest
import hashlib
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from src.hospital.main import app
from src.hospital.database import drop_db, seed_db, engine
from src.hospital.models import Sensor, Measurement, User, AnonymMeasurement, SensorReplayState
from src.hospital.storage import protect_value
from src.common.settings import load_hospital_secrets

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
            row = Measurement(sensor_id=sensor.id, value="")
            session.add(row)
            session.flush()
            protect_value(row, "Heart Rate 85")
            
        # 2. Seed anonymized measurements for Researcher tests (NEW)
        for kind, value in [("heart_rate", "85"), ("blood_pressure", "120/80")]:
            row = AnonymMeasurement(sensor_type=kind, value="")
            session.add(row)
            session.flush()
            protect_value(row, value)

        keys = load_hospital_secrets()["sensor_keys"]
        for sensor in session.exec(select(Sensor)).all():
            session.add(SensorReplayState(sensor_id=sensor.id, last_counter=0,
                key_fingerprint=hashlib.sha256(keys[sensor.sensor_uuid]).hexdigest()))
        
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
