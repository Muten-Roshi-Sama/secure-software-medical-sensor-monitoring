from fastapi import APIRouter, Depends
from sqlmodel import Session, select
from ..database import engine
from ..models import User, Sensor, Measurement
from ..dependencies import RoleChecker

router = APIRouter(prefix="/api/patient", tags=["Patient"])
require_patient = RoleChecker(["patient"])

@router.get("/me/measurements")
def get_my_measurements(current_user: User = Depends(require_patient)):
    with Session(engine) as session:
        sensors = session.exec(select(Sensor).where(Sensor.patient_id == current_user.id)).all()
        sensor_ids = [s.id for s in sensors]
        measurements = session.exec(select(Measurement).where(Measurement.sensor_id.in_(sensor_ids))).all()
        return {"measurements": [{"value": m.value, "time": m.recorded_at} for m in measurements]}