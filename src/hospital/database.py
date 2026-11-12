import json
import os
import bcrypt # NEW IMPORT
from sqlmodel import Session, create_engine, select
from .models import User, Sensor, DoctorPatientLink, SQLModel

DB_PATH = os.getenv("HOSPITAL_DB_PATH", os.path.join(os.path.dirname(__file__), "hospital.db"))
SEED_FILE_PATH = os.path.join(os.path.dirname(__file__), "../../data/seed.json")
engine = create_engine(f"sqlite:///{DB_PATH}")

def drop_db():
    SQLModel.metadata.drop_all(engine)
    print("[!] Database dropped.")

def seed_db(db_engine=None):
    db_engine = db_engine if db_engine is not None else engine
    SQLModel.metadata.create_all(db_engine)
    with Session(db_engine) as session:
        if session.exec(select(User)).first():
            return

        with open(SEED_FILE_PATH, "r") as f:
            seed_data = json.load(f)

        # Insert Users with HASHED passwords
        for u in seed_data["users"]:
            # Hash the plaintext password from JSON
            hashed_pw = bcrypt.hashpw(u["password"].encode('utf-8'), bcrypt.gensalt()).decode('utf-8')     #! hashing and salting !
            session.add(User(username=u["username"], role=u["role"], password_hash=hashed_pw))
        session.commit()

        # Insert Sensors & Assignments (Same as before)
        for s in seed_data["sensors"]:
            patient = session.exec(select(User).where(User.username == s["patient_username"])).first()
            if patient:
                session.add(Sensor(sensor_uuid=s["sensor_uuid"], sensor_type=s["sensor_type"], patient_id=patient.id))
        
        for assignment in seed_data["doctor_assignments"]:
            doctor = session.exec(select(User).where(User.username == assignment["doctor_username"])).first()
            patient = session.exec(select(User).where(User.username == assignment["patient_username"])).first()
            if doctor and patient:
                session.add(DoctorPatientLink(doctor_id=doctor.id, patient_id=patient.id))
        session.commit()
        print("[*] Database seeded with hashed passwords.")

def init_db_and_seed():
    seed_db()
