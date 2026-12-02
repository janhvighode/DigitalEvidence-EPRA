from typing import List

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from database.database import get_db
from models.user import User
from services.evidence_service import authorize_case_access
from services.timeline_service import create_timeline_event
from utils.current_user import get_current_user

from services.report_service import (
    generate_case_pdf_report,
    get_completed_reports,
    get_report_details,
    search_reports,
)

from schemas.report import (
    ReportListResponse,
    ReportDetailResponse
)

router = APIRouter(
    prefix="/reports",
    tags=["Reports"]
)


# ==========================================
# Get All Reports
# ==========================================

@router.get(
    "/",
    response_model=List[ReportListResponse]
)
def fetch_reports(
    db: Session = Depends(get_db)
):
    return get_completed_reports(db)


# ==========================================
# Search Reports
# ==========================================

@router.get("/search")
def search_report(
    keyword: str,
    db: Session = Depends(get_db)
):
    return search_reports(db, keyword)


# ==========================================
# View Report Details
# ==========================================

@router.get(
    "/{case_id}",
    response_model=ReportDetailResponse
)
def fetch_report(
    case_id: int,
    db: Session = Depends(get_db)
):

    report = get_report_details(db, case_id)

    if report is None:
        raise HTTPException(
            status_code=404,
            detail="Report not found"
        )

    return report


# ==========================================
# Download Authorized Case Forensic PDF Report
# ==========================================

@router.get("/{case_id}/download")
def download_report(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = authorize_case_access(db, case_id, current_user)
    pdf_path, download_filename = generate_case_pdf_report(
        db=db,
        case=case,
        current_user=current_user,
    )
    role_map = {1: "Admin", 2: "Investigator", 3: "Cyber Expert"}
    create_timeline_event(
        db=db,
        case_id=case.id,
        event=f"Forensic PDF Report generated & downloaded ({download_filename})",
        performed_by=current_user.id,
        performed_by_role=role_map.get(current_user.role_id, "Authorized User"),
    )
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=download_filename,
    )