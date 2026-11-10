# src/hospital/routes/patient.py
# libs
from fastapi import APIRouter, Depends
from sqlmodel import Session, select

# db
from ..database import engine, User, Sensor, Measurement

# security
from ..security.audit import log_action
from ..security.dependencies import RoleChecker


router = APIRouter(prefix="/api/patient", tags=["Patient"])
require_patient = RoleChecker(["patient"])


@router.get("/me/measurements")
def get_my_measurements(current_user: User = Depends(require_patient)):
    with Session(engine) as session:
        sensors = session.exec(select(Sensor).where(Sensor.patient_id == current_user.id)).all()
        sensor_ids = [s.id for s in sensors]
        measurements = session.exec(
            select(Measurement).where(Measurement.sensor_id.in_(sensor_ids))
        ).all() if sensor_ids else []

        log_action(session, actor=current_user, action="read_own_measurements", result="success")
        session.commit()
        return {"patient_id": current_user.id,
                "measurements": [{"value": m.value, "time": m.recorded_at} for m in measurements]}