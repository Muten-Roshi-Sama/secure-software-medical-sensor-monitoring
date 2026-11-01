# src/hospital/routes/patient.py
from fastapi import APIRouter, Depends
from sqlmodel import Session, select
from ..database import engine
from ..models import User, Sensor, Measurement
from ..dependencies import RoleChecker
from ..storage import read_value

router = APIRouter(prefix="/api/patient", tags=["Patient"])
require_patient = RoleChecker(["patient"])

@router.get("/me/measurements")
def get_my_measurements(current_user: User = Depends(require_patient)):
    """Fetch measurements only for the authenticated patient."""
    with Session(engine) as session:
        # Find the sensors owned by the patient (using ID from the token)
        sensors = session.exec(select(Sensor).where(Sensor.patient_id == current_user.id)).all()
        sensor_ids = [s.id for s in sensors]
        
        if not sensor_ids:
            return {"measurements": []}
            
        measurements = session.exec(
            select(Measurement).where(Measurement.sensor_id.in_(sensor_ids))
        ).all()
        
        return {
            "patient_id": current_user.id,
            "measurements": [{"value": read_value(m), "time": m.recorded_at} for m in measurements]
        }
