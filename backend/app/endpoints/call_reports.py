from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session as DbSession

from app.core import call_reports
from app.database import get_db
from app.endpoints.deps import get_current_manager, get_current_viewer
from app.models import User
from app.schemas import CallReportDetailOut, CallReportOut, PathId

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("", response_model=list[CallReportOut])
def list_reports(current_user: User = Depends(get_current_viewer), db: DbSession = Depends(get_db)):
    return call_reports.list_reports(db, current_user)


@router.get("/{call_id}", response_model=CallReportDetailOut)
def get_report(
    call_id: PathId,
    current_user: User = Depends(get_current_viewer),
    db: DbSession = Depends(get_db),
):
    return call_reports.get_report(db, current_user, call_id)


@router.post("/{call_id}/summary", status_code=status.HTTP_202_ACCEPTED)
def regenerate_summary(
    call_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
) -> dict[str, str]:
    return call_reports.regenerate_summary(db, current_user, call_id)
