# src/hospital/routes/researcher.py
from fastapi import APIRouter, Depends
from sqlmodel import Session, select
from ..database import engine
from ..models import User, AnonymMeasurement
from ..dependencies import RoleChecker
from ..storage import read_value

router = APIRouter(prefix="/api/researcher", tags=["Researcher"])
require_researcher = RoleChecker(["researcher"])

@router.get("/anonymized-data")
def get_anonymized_data(current_user: User = Depends(require_researcher)):
    """Fetch all anonymized measurements for research purposes."""
    with Session(engine) as session:
        # We only query the AnonymMeasurement table, which has no PII (Personally Identifiable Information)
        data = session.exec(select(AnonymMeasurement)).all()

        return {
            "total_records": len(data),
            "data": [
                {"sensor_type": d.sensor_type, "value": read_value(d), "time": d.recorded_at}
                for d in data
            ]
        }
