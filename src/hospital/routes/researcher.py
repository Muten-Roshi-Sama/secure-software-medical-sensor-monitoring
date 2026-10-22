from fastapi import APIRouter, Depends
from sqlmodel import Session, select
from ..database import engine
from ..models import AnonymMeasurement
from ..dependencies import RoleChecker

router = APIRouter(prefix="/api/researcher", tags=["Researcher"])
require_researcher = RoleChecker(["researcher"])

@router.get("/anonymized-data")
def get_anonymized_data(current_user: User = Depends(require_researcher)):
    with Session(engine) as session:
        data = session.exec(select(AnonymMeasurement)).all()
        return {"total_records": len(data), "data": data}