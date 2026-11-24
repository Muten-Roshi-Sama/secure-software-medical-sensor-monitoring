# tests/test_database.py
from sqlalchemy import inspect
from sqlmodel import SQLModel, Session, create_engine, select
from src.hospital import database
from src.hospital.database import engine
from src.hospital.database import (
    User, Sensor, 
    DoctorPatientLink, 
    Measurement, 
    AnonymMeasurement,
    AuditLog
)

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


def test_startup_adds_audit_table_without_changing_existing_data(tmp_path, monkeypatch):
    test_engine = create_engine(f"sqlite:///{tmp_path / 'existing.db'}")
    existing_tables = [table for table in SQLModel.metadata.sorted_tables if table.name != "audit_log"]
    SQLModel.metadata.create_all(test_engine, tables=existing_tables)
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database.database, "engine", test_engine)
    try:
        with Session(test_engine) as session:
            session.add(User(id=1, username="test_patient", role="patient", password_hash="test-hash"))
            session.add(User(id=2, username="test_doctor", role="doctor", password_hash="test-hash"))
            session.add(Sensor(id=1, sensor_uuid="test-sensor", sensor_type="heart_rate", patient_id=1, aes_key_hex="00" * 32, ed25519_public_key_hex="00" * 32,))
            session.add(DoctorPatientLink(doctor_id=2, patient_id=1))
            session.add(Measurement(sensor_id=1, value="85"))
            session.add(AnonymMeasurement(sensor_type="heart_rate", value="85"))
            session.commit()
        with test_engine.connect() as connection:
            before = {table.name: connection.execute(table.select()).all() for table in existing_tables}
        assert not inspect(test_engine).has_table("audit_log")

        database.init_db_and_seed()
        database.init_db_and_seed()  # Repeated startup must also preserve existing data.

        assert inspect(test_engine).has_table("audit_log")
        with test_engine.connect() as connection:
            after = {table.name: connection.execute(table.select()).all() for table in existing_tables}
        assert after == before
        with Session(test_engine) as session:
            assert session.exec(select(AuditLog)).all() == []
    finally:
        test_engine.dispose()
