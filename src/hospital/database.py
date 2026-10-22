import json
import os
from sqlmodel import Session, create_engine, select
from .models import User, Sensor, DoctorPatientLink, SQLModel

# Define paths
DB_PATH = os.path.join(os.path.dirname(__file__), "hospital.db")
SEED_FILE_PATH = os.path.join(os.path.dirname(__file__), "../../data/seed.json")

# Create the SQLite engine
engine = create_engine(f"sqlite:///{DB_PATH}")

def drop_db():
    """Drops all tables from the database."""
    SQLModel.metadata.drop_all(engine)
    print("[!] Database dropped.")

def seed_db():
    """Creates tables and inserts seed data."""
    SQLModel.metadata.create_all(engine)
    
    with Session(engine) as session:
        # Check if already seeded
        if session.exec(select(User)).first():
            print("[*] Database already contains data. Skipping seed.")
            return

        print("[*] Seeding database from seed.json...")
        try:
            with open(SEED_FILE_PATH, "r") as f:
                seed_data = json.load(f)
        except FileNotFoundError:
            print(f"[!] Error: Could not find seed file at {SEED_FILE_PATH}")
            return

        # Insert Users
        for u in seed_data["users"]:
            session.add(User(username=u["username"], role=u["role"], password_hash=u["password"]))
        session.commit()

        # Insert Sensors
        for s in seed_data["sensors"]:
            patient = session.exec(select(User).where(User.username == s["patient_username"])).first()
            if patient:
                session.add(Sensor(sensor_uuid=s["sensor_uuid"], sensor_type=s["sensor_type"], patient_id=patient.id))
        
        # Insert Doctor Assignments
        for assignment in seed_data["doctor_assignments"]:
            doctor = session.exec(select(User).where(User.username == assignment["doctor_username"])).first()
            patient = session.exec(select(User).where(User.username == assignment["patient_username"])).first()
            if doctor and patient:
                session.add(DoctorPatientLink(doctor_id=doctor.id, patient_id=patient.id))

        session.commit()
        print("[*] Database seeded successfully.")

def init_db_and_seed():
    """Called on startup."""
    seed_db()