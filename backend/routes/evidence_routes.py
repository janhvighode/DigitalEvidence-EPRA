from pathlib import Path
from typing import List, Optional
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    UploadFile,
    File,
    Form,
    status
)
from fastapi.responses import FileResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from database.database import get_db
from models.evidence import Evidence
from models.user import User
from utils.current_user import get_current_user

from schemas.evidence import (
    EvidenceListItem,
    EvidenceUploadResponse
)
from schemas.hash_verification import (
    CaseHashSummaryResponse,
    SingleEvidenceHashDetailsResponse
)
from services.evidence_service import (
    authorize_case_access,
    create_case_evidence,
    get_case_evidence_list,
    get_evidence_details
)
from services.hash_verification_service import HashVerificationService
from services.storage_service import StorageService
from services.cbir_integration_service import is_image_evidence_record
from preprocessing import validate_image_file


router = APIRouter(
    prefix="/cases",
    tags=["Evidence & Hash Verification"]
)


# ============================================================
# 1. CASE HASH SUMMARY
# ============================================================

@router.get(
    "/{case_id}/hash-verification/summary",
    response_model=CaseHashSummaryResponse
)
def fetch_case_hash_summary(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Returns case-wise hash summary metrics (Total, Verified, Tampered, Pending)
    for the selected case only. Scoped strictly by role and case assignment.
    """
    case = authorize_case_access(db, case_id, current_user)
    return HashVerificationService.get_case_hash_summary(db, case)


# ============================================================
# 2. CASE EVIDENCE LIST
# ============================================================

@router.get(
    "/{case_id}/evidence",
    response_model=List[EvidenceListItem]
)
def fetch_case_evidence(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Returns list of digital evidence files belonging strictly to the selected case.
    """
    case = authorize_case_access(db, case_id, current_user)
    return get_case_evidence_list(db, case)


# ============================================================
# 3. SINGLE EVIDENCE HASH DETAILS
# ============================================================

@router.get(
    "/{case_id}/evidence/{evidence_id}/hash-verification",
    response_model=SingleEvidenceHashDetailsResponse
)
def fetch_evidence_hash_details(
    case_id: str,
    evidence_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Returns detailed forensic verification results for a single evidence item,
    including current SHA-256, reference hash, and integrity status.
    """
    case = authorize_case_access(db, case_id, current_user)
    return get_evidence_details(db, case, evidence_id)


# ============================================================
# 4. EVIDENCE INGESTION / UPLOAD
# ============================================================

@router.post(
    "/{case_id}/evidence",
    response_model=EvidenceUploadResponse,
    status_code=status.HTTP_201_CREATED
)
async def upload_evidence(
    case_id: str,
    file: UploadFile = File(...),
    original_hash: Optional[str] = Form(None),
    category: Optional[str] = Form(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Authenticated evidence upload for a selected case:
    - Verifies case access for current_user
    - Saves file to isolated storage
    - Validates image integrity when uploading image evidence
    - Runs Member 5 HashService to generate real SHA-256
    - Records Evidence and EvidenceHash entities and indexes CBIR features
    """
    case = authorize_case_access(db, case_id, current_user)

    file_data = await StorageService.save_uploaded_file(file, case.id)

    # Validate image uploads (empty/corrupted/oversized images rejected cleanly)
    if str(file_data.get("file_type", "")).lower() == "image":
        is_valid_img, img_err = validate_image_file(file_data["file_path"])
        if not is_valid_img:
            try:
                Path(file_data["file_path"]).unlink(missing_ok=True)
            except OSError:
                pass
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=img_err or "Invalid or corrupted image file."
            )

    new_evidence, new_hash, cbir_reg = create_case_evidence(
        db=db,
        case=case,
        file_data=file_data,
        current_user=current_user,
        original_hash=original_hash,
        category=category
    )

    return EvidenceUploadResponse(
        message="Evidence uploaded and SHA-256 hash computed successfully",
        evidence_id=new_evidence.evidence_id,
        file_name=new_evidence.file_name,
        category=cbir_reg.get("category") if cbir_reg.get("indexed") else new_evidence.file_type,
        file_size=new_evidence.file_size,
        current_hash=new_hash.current_hash,
        integrity_status=new_hash.integrity_status,
        cbir_indexed=bool(cbir_reg.get("indexed", False))
    )


@router.get("/{case_id}/evidence/{evidence_id}/preview")
def preview_case_evidence_image(
    case_id: str,
    evidence_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Authorized, case-scoped image preview endpoint for displaying evidence images in the UI.
    """
    case = authorize_case_access(db, case_id, current_user)
    ident = str(evidence_id).strip()
    ev = db.query(Evidence).filter(
        Evidence.case_id == case.id,
        or_(
            Evidence.evidence_id.ilike(ident),
            Evidence.id == int(ident) if ident.isdigit() else False
        )
    ).first()
    if not ev:
        raise HTTPException(status_code=404, detail=f"Evidence '{evidence_id}' not found in this case.")
    if not is_image_evidence_record(ev):
        raise HTTPException(status_code=400, detail="Preview is only available for image evidence.")
    img_path = Path(ev.file_path or "")
    if not img_path.is_file():
        raise HTTPException(status_code=404, detail="Image file not found on disk.")
    return FileResponse(path=str(img_path), filename=ev.file_name)
