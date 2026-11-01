# src/hospital/routes/doctor.py
from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from ..database import engine
from ..models import User, Sensor, DoctorPatientLink, Measurement
from ..dependencies import RoleChecker
from ..storage import read_value

router = APIRouter(prefix="/api/doctor", tags=["Doctor"])
require_doctor = RoleChecker(["doctor"])

@router.get("/patients")
def get_my_patients(current_user: User = Depends(require_doctor)):
    """Fetch the list of patients assigned to this doctor."""
    with Session(engine) as session:
        # We join the DoctorPatientLink table with the User table to get patient details in one query
        statement = (
            select(User)
            .join(DoctorPatientLink, User.id == DoctorPatientLink.patient_id)
            .where(DoctorPatientLink.doctor_id == current_user.id)
        )
        patients = session.exec(statement).all()
        
        # Return ID and username so the client knows what to ask for next
        return {
            "patients": [{"id": p.id, "username": p.username} for p in patients]
        }

@router.get("/patient/{patient_id}/measurements")
def get_patient_measurements(patient_id: int, current_user: User = Depends(require_doctor)):
    """Fetch measurements for a specific patient. Enforces Object-Level Authorization."""
    with Session(engine) as session:
        # 1. SECURITY CHECK: Is this doctor explicitly assigned to this patient?
        assignment = session.exec(
            select(DoctorPatientLink)
            .where(DoctorPatientLink.doctor_id == current_user.id)
            .where(DoctorPatientLink.patient_id == patient_id)
        ).first()

        if not assignment:
            # Deny by default. Do not leak whether the patient exists or not.
            raise HTTPException(status_code=403, detail="Not authorized to view this patient.")
        
        # 2. Fetch the patient's sensors
        sensors = session.exec(select(Sensor).where(Sensor.patient_id == patient_id)).all()
        sensor_ids = [s.id for s in sensors]

        if not sensor_ids:
            return {"patient_id": patient_id, "measurements": []}

        # 3. Fetch measurements for those sensors
        measurements = session.exec(
            select(Measurement).where(Measurement.sensor_id.in_(sensor_ids))
        ).all()
        
        return {
            "patient_id": patient_id, 
            "measurements": [{"value": read_value(m), "time": m.recorded_at} for m in measurements]
        }
