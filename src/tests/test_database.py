import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

# Import our app and database logic
from src.hospital.main import app
from src.hospital.database import drop_db, seed_db, engine
from src.hospital.models import User, Sensor, DoctorPatientLink

# Initialize the test client (simulates HTTP requests without running uvicorn)
client = TestClient(app)

@pytest.fixture(scope="module", autouse=True)
def setup_and_teardown_db():
    """Fixture to reset the DB before tests and clean up after."""
    drop_db()
    seed_db()
    yield # This is where the tests run
    drop_db()
    seed_db() # Re-seed so your local dev environment is ready to use

def test_db_seeding():
    """Test that the database seeded the correct number of rows."""
    with Session(engine) as session:
        users = session.exec(select(User)).all()
        sensors = session.exec(select(Sensor)).all()
        links = session.exec(select(DoctorPatientLink)).all()

        assert len(users) == 5
        assert len(sensors) == 3
        assert len(links) == 3

def test_db_relationships():
    """Test that foreign keys correctly link patients to sensors and doctors."""
    with Session(engine) as session:
        # Find patient_john
        john = session.exec(select(User).where(User.username == "patient_john")).first()
        assert john is not None
        
        # Verify John owns exactly 2 sensors
        john_sensors = session.exec(select(Sensor).where(Sensor.patient_id == john.id)).all()
        assert len(john_sensors) == 2
        
        # Find dr_smith
        smith = session.exec(select(User).where(User.username == "dr_smith")).first()
        
        # Verify dr_smith is linked to patient_john in the assignment table
        link = session.exec(
            select(DoctorPatientLink)
            .where(DoctorPatientLink.doctor_id == smith.id)
            .where(DoctorPatientLink.patient_id == john.id)
        ).first()
        assert link is not None

def test_api_health_check():
    """Test the basic health endpoint."""
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"

def test_api_dev_reset():
    """Test that the reset endpoint works."""
    response = client.post("/api/dev/reset")
    assert response.status_code == 200
    assert "reset" in response.json()["message"].lower()