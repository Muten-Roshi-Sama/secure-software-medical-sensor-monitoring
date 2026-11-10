# src/hospital/routes/doctor.py
# libs
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlmodel import Session, select

# db
from ..database import engine, User, Sensor, DoctorPatientLink, Measurement

# security
from ..security.audit import log_action, log_denial
from ..security.dependencies import RoleChecker
from ..security.rate_limit import limiter

# config
from src.hospital.config import RATE_LIMIT_DOCTOR_PER_IP


router = APIRouter(prefix="/api/doctor", tags=["Doctor"])
require_doctor = RoleChecker(["doctor"])


@router.get("/patients")
@limiter.limit(f"{RATE_LIMIT_DOCTOR_PER_IP}/minute")
def get_my_patients(
    request: Request,
    response: Response,
    current_user: User = Depends(require_doctor),
):
    with Session(engine) as session:
        statement = (
            select(User)
            .join(DoctorPatientLink, User.id == DoctorPatientLink.patient_id)
            .where(DoctorPatientLink.doctor_id == current_user.id)
        )
        patients = session.exec(statement).all()
        log_action(session, actor=current_user, action="list_patients", result="success")
        session.commit()
        return {"patients": [{"id": p.id, "username": p.username} for p in patients]}


@router.get("/patient/{patient_id}/measurements")
@limiter.limit(f"{RATE_LIMIT_DOCTOR_PER_IP}/minute")
def get_patient_measurements(
    patient_id: int,
    request: Request,
    response: Response,
    current_user: User = Depends(require_doctor),
):
    with Session(engine) as session:
        assignment = session.exec(
            select(DoctorPatientLink)
            .where(DoctorPatientLink.doctor_id == current_user.id)
            .where(DoctorPatientLink.patient_id == patient_id)
        ).first()

        if not assignment:
            log_denial(current_user, "read_measurements",
                       resource_type="patient", resource_id=patient_id,
                       details="not assigned")
            raise HTTPException(status_code=403, detail="Not authorized to view this patient.")

        sensors = session.exec(select(Sensor).where(Sensor.patient_id == patient_id)).all()
        sensor_ids = [s.id for s in sensors]
        measurements = session.exec(
            select(Measurement).where(Measurement.sensor_id.in_(sensor_ids))
        ).all() if sensor_ids else []

        log_action(session, actor=current_user, action="read_measurements",
                   resource_type="patient", resource_id=patient_id, result="success")
        session.commit()
        return {"patient_id": patient_id,
                "measurements": [{"value": m.value, "time": m.recorded_at} for m in measurements]}


