# src/hospital/routes/researcher.py
from fastapi import APIRouter, Depends
from sqlmodel import Session, select
from ..database import engine
from ..models import User, AnonymMeasurement
from ..dependencies import RoleChecker
from ..audit import log_action


router = APIRouter(prefix="/api/researcher", tags=["Researcher"])
require_researcher = RoleChecker(["researcher"])


@router.get("/anonymized-data")
def get_anonymized_data(current_user: User = Depends(require_researcher)):
    with Session(engine) as session:
        data = session.exec(select(AnonymMeasurement)).all()
        log_action(session, actor=current_user, action="read_anonymized_data",
                   result="success", details=f"records={len(data)}")
        session.commit()
        return {"total_records": len(data),
                "data": [{"sensor_type": d.sensor_type, "value": d.value, "time": d.recorded_at}
                         for d in data]}