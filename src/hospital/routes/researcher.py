# src/hospital/routes/researcher.py
# libs
from fastapi import APIRouter, Depends, Request, Response
from sqlmodel import Session, select

# db
from ..database import engine, User, AnonymMeasurement

# security
from ..security.audit import log_action
from ..security.dependencies import RoleChecker
from ..security.rate_limit import limiter

# config
from src.hospital.config import RATE_LIMIT_RESEARCHER_PER_IP


router = APIRouter(prefix="/api/researcher", tags=["Researcher"])
require_researcher = RoleChecker(["researcher"])


@router.get("/anonymized-data")
@limiter.limit(f"{RATE_LIMIT_RESEARCHER_PER_IP}/minute")
def get_anonymized_data(
    request: Request,
    response: Response,
    current_user: User = Depends(require_researcher),
):
    with Session(engine) as session:
        data = session.exec(select(AnonymMeasurement)).all()
        log_action(session, actor=current_user, action="read_anonymized_data",
                   result="success", details=f"records={len(data)}")
        session.commit()
        return {"total_records": len(data),
                "data": [{"sensor_type": d.sensor_type, "value": d.value, "time": d.recorded_at}
                         for d in data]}