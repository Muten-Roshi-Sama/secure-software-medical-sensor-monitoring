# tests/test_database.py
from sqlmodel import Session, select
from src.hospital.database import engine
from src.hospital.database import User, Sensor, DoctorPatientLink

def test_db_seeding():
    with Session(engine) as session:
        users = session.exec(select(User)).all()
        sensors = session.exec(select(Sensor)).all()
        links = session.exec(select(DoctorPatientLink)).all()
        assert len(users) == 5
        assert len(sensors) == 3
        assert len(links) == 3

def test_db_relationships():
    with Session(engine) as session:
        john = session.exec(select(User).where(User.username == "patient_john")).first()
        john_sensors = session.exec(select(Sensor).where(Sensor.patient_id == john.id)).all()
        assert len(john_sensors) == 2