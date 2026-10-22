from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from ..database import engine
from ..models import User, Sensor, DoctorPatientLink, Measurement
from ..dependencies import RoleChecker

router = APIRouter(prefix="/api/doctor", tags=["Doctor"])
require_doctor = RoleChecker(["doctor"])

@router.get("/patients")
def get_my_patients(current_user: User = Depends(require_doctor)):
    with Session(engine) as session:
        links = session.exec(select(DoctorPatientLink).where(DoctorPatientLink.doctor_id == current_user.id)).all()
        return {"patients": [session.get(User, link.patient_id).username for link in links]}

@router.get("/patient/{patient_id}/measurements")
def get_patient_measurements(patient_id: int, current_user: User = Depends(require_doctor)):
    with Session(engine) as session:
        # Enforce Object-Level Authorization
        assignment = session.exec(select(DoctorPatientLink)
            .where(DoctorPatientLink.doctor_id == current_user.id)
            .where(DoctorPatientLink.patient_id == patient_id)).first()
        if not assignment:
            raise HTTPException(status_code=403, detail="Not authorized to view this patient.")
        
        sensors = session.exec(select(Sensor).where(Sensor.patient_id == patient_id)).all()
        sensor_ids = [s.id for s in sensors]
        measurements = session.exec(select(Measurement).where(Measurement.sensor_id.in_(sensor_ids))).all()
        return {"patient_id": patient_id, "measurements": [{"value": m.value, "time": m.recorded_at} for m in measurements]}