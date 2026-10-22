# # src/hospital/database.py
# import json
# import os
# from sqlmodel import Session, create_engine, select
# from .models import User, Sensor, DoctorPatientLink, Measurement, AnonymMeasurement, SQLModel

# # Define the SQLite connection
# DB_PATH = os.path.join(os.path.dirname(__file__), "hospital.db")
# engine = create_engine(f"sqlite:///{DB_PATH}")

# # Path to your seed file
# SEED_FILE_PATH = os.path.join(os.path.dirname(__file__), "../../data/seed.json")

# def init_db_and_seed():
#     # 1. Create all tables based on the SQLModel classes
#     SQLModel.metadata.create_all(engine)
#     print("[*] Tables created successfully.")

#     # 2. Check if the database is already seeded
#     with Session(engine) as session:
#         statement = select(User)
#         existing_user = session.exec(statement).first()
        
#         if existing_user:
#             print("[*] Database already seeded. Skipping.")
#             return

#         print("[*] Seeding database from seed.json...")
#         with open(SEED_FILE_PATH, "r") as f:
#             seed_data = json.load(f)

#         # 3. Insert Users
#         for u in seed_data["users"]:
#             new_user = User(username=u["username"], role=u["role"], password_hash=u["password"])
#             session.add(new_user)
        
#         # Commit to get the auto-generated IDs for users
#         session.commit()

#         # 4. Insert Sensors and link them to patients
#         for s in seed_data["sensors"]:
#             # Find the patient ID by username
#             patient = session.exec(select(User).where(User.username == s["patient_username"])).first()
            
#             if patient:
#                 new_sensor = Sensor(
#                     sensor_uuid=s["sensor_uuid"],
#                     sensor_type=s["sensor_type"],
#                     patient_id=patient.id
#                 )
#                 session.add(new_sensor)
        
#         # 5. Insert Doctor Assignments (Link table)
#         for assignment in seed_data["doctor_assignments"]:
#             doctor = session.exec(select(User).where(User.username == assignment["doctor_username"])).first()
#             patient = session.exec(select(User).where(User.username == assignment["patient_username"])).first()

#             if doctor and patient:
#                 link = DoctorPatientLink(doctor_id=doctor.id, patient_id=patient.id)
#                 session.add(link)

#         session.commit()
#         print("[*] Database seeded successfully.")

# if __name__ == "__main__":
#     init_db_and_seed()