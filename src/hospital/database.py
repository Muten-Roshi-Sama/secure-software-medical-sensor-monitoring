"""Private runtime database; seeding is an explicit setup/test operation."""

import json
import os
from pathlib import Path

import bcrypt
from sqlalchemy import event
from sqlmodel import Session, create_engine, select

from src.common.settings import load_hospital_secrets, runtime_root
from .models import User, Sensor, DoctorPatientLink, SQLModel

DB_PATH = Path(os.environ.get("HOSPITAL_DB_PATH", runtime_root() / "hospital" / "hospital.db"))
SEED_FILE_PATH = Path(__file__).resolve().parents[2] / "data" / "seed.json"
engine = create_engine(
    f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False, "timeout": 10}
)


@event.listens_for(engine, "connect")
def _configure_sqlite(connection, _record):
    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA synchronous=FULL")
    cursor.close()


def drop_db():
    """For explicit trusted setup/tests, never for automatic server startup."""
    SQLModel.metadata.drop_all(engine)


def seed_db():
    """Seed the team's demo data only in the selected runtime/test database."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        if session.exec(select(User)).first():
            return
        seed_data = json.loads(SEED_FILE_PATH.read_text(encoding="utf-8"))
        for item in seed_data["users"]:
            password_hash = bcrypt.hashpw(
                item["password"].encode("utf-8"), bcrypt.gensalt()
            ).decode("utf-8")
            session.add(User(username=item["username"], role=item["role"], password_hash=password_hash))
        session.commit()
        for item in seed_data["sensors"]:
            patient = session.exec(select(User).where(User.username == item["patient_username"])).first()
            if patient:
                session.add(Sensor(sensor_uuid=item["sensor_uuid"], sensor_type=item["sensor_type"], patient_id=patient.id))
        for assignment in seed_data["doctor_assignments"]:
            doctor = session.exec(select(User).where(User.username == assignment["doctor_username"])).first()
            patient = session.exec(select(User).where(User.username == assignment["patient_username"])).first()
            if doctor and patient:
                session.add(DoctorPatientLink(doctor_id=doctor.id, patient_id=patient.id))
        session.commit()


def init_db_and_seed():
    """Keep the team's startup hook name, but never silently seed/reset state."""
    load_hospital_secrets()
    if not DB_PATH.is_file():
        raise RuntimeError("Hospital database is missing; run the trusted demo setup first.")
    SQLModel.metadata.create_all(engine)
