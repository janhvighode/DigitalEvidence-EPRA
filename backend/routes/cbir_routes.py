import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from database.database import get_db
from models.user import User
from services.cbir_integration_service import (
    build_case_image_evidence_list,
    get_case_cbir_capabilities,
    run_case_cbir_for_evidence,
    run_case_cbir_for_uploaded_query,
    run_case_cbir_text_search,
)
from services.multimodal_integration_service import (
    build_case_multimodal_evidence_list,
    run_case_multimodal_retrieval,
)
from services.evidence_service import authorize_case_access
from services.timeline_service import create_timeline_event
from utils.current_user import get_current_user


router = APIRouter(
    prefix="/cases",
    tags=["CBIR - Content-Based Image Retrieval"],
)


class CaseCBIRCompareRequest(BaseModel):
    query_evidence_id: Optional[str] = Field(None, description="Query evidence ID")
    evidence_id: Optional[str] = Field(None, description="Alias for query_evidence_id")
    image_id: Optional[str] = Field(None, description="Alias for query_evidence_id")
    top_k: int = Field(5, ge=1, le=50)

    @model_validator(mode="before")
    @classmethod
    def resolve_aliases(cls, values: Any) -> Any:
        if isinstance(values, dict):
            q_id = (
                values.get("query_evidence_id")
                or values.get("evidence_id")
                or values.get("image_id")
            )
            if q_id:
                clean_q_id = str(q_id).strip()
                values["query_evidence_id"] = clean_q_id
                values["evidence_id"] = clean_q_id
        return values

    @property
    def resolved_query_evidence_id(self) -> Optional[str]:
        val = self.query_evidence_id or self.evidence_id or self.image_id
        return str(val).strip() if val else None


@router.get(
    "/{case_id}/cbir/eligible-images",
    status_code=status.HTTP_200_OK,
    summary="List eligible image evidence in a case across all categories",
)
def get_case_cbir_eligible_images(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = authorize_case_access(db, case_id, current_user)
    items = build_case_image_evidence_list(db, case)
    return {
        "case_id": str(case.case_id),
        "eligible_image_count": len(items),
        "eligible_images": [
            {
                "evidence_id": item["evidence_id"],
                "file_name": item["file_name"],
                "category": item["category"],
                "preview_url": item["preview_url"],
            }
            for item in items
        ],
    }


@router.post(
    "/{case_id}/cbir/compare",
    status_code=status.HTTP_200_OK,
    summary="Compare a stored case image against all eligible images in the same case",
)
def compare_case_cbir_image(
    case_id: str,
    payload: CaseCBIRCompareRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = authorize_case_access(db, case_id, current_user)
    query_id = payload.resolved_query_evidence_id
    if not query_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="query_evidence_id (or evidence_id / image_id) is required.",
        )

    code, body = run_case_cbir_for_evidence(
        db=db,
        case=case,
        query_evidence_id=query_id,
        top_k=payload.top_k,
    )
    if code != 200:
        raise HTTPException(status_code=code, detail=body.get("detail", "CBIR failed."))

    create_timeline_event(
        db=db,
        case_id=case.id,
        event=f"CBIR comparison executed for {query_id} (SI={body.get('semantic_score')})",
        performed_by=current_user.id,
        performed_by_role="Cyber Expert",
    )
    return body


@router.post(
    "/{case_id}/cbir/search-upload",
    status_code=status.HTTP_200_OK,
    summary="Upload a query image and retrieve Top-K similar images within the case",
)
async def search_case_cbir_by_upload(
    case_id: str,
    file: UploadFile = File(...),
    category: Optional[str] = Form(None),
    top_k: int = Form(5),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = authorize_case_access(db, case_id, current_user)
    original_name = Path(file.filename or "query.jpg").name
    suffix = Path(original_name).suffix.lower()

    tmp_dir = Path(tempfile.mkdtemp(prefix="cbir_query_"))
    tmp_path = tmp_dir / f"query{suffix}"
    try:
        with open(tmp_path, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                out.write(chunk)

        code, body = run_case_cbir_for_uploaded_query(
            db=db,
            case=case,
            temp_image_path=str(tmp_path),
            query_filename=original_name,
            query_category=category,
            top_k=top_k,
        )
        if code != 200:
            raise HTTPException(status_code=code, detail=body.get("detail", "CBIR search failed."))
        return body
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


class CaseCBIRTextSearchRequest(BaseModel):
    query_text: str = Field(..., description="Natural-language image search query")
    category: Optional[str] = Field(None, description="Optional image category filter")
    top_k: int = Field(5, ge=1, le=50)


@router.get(
    "/{case_id}/cbir/capabilities",
    status_code=status.HTTP_200_OK,
    summary="Report availability of Dual-Mode CBIR capabilities for a case",
)
def get_case_cbir_dual_mode_capabilities(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = authorize_case_access(db, case_id, current_user)
    return get_case_cbir_capabilities(db, case)


@router.post(
    "/{case_id}/cbir/search-text",
    status_code=status.HTTP_200_OK,
    summary="Mode B: Natural-language semantic text-to-image CBIR search within the case",
)
def search_case_cbir_by_text(
    case_id: str,
    payload: CaseCBIRTextSearchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = authorize_case_access(db, case_id, current_user)
    code, body = run_case_cbir_text_search(
        db=db,
        case=case,
        query_text=payload.query_text,
        top_k=payload.top_k,
        category_filter=payload.category,
    )
    if code != 200:
        raise HTTPException(status_code=code, detail=body.get("detail", "Semantic text CBIR failed."))

    if body.get("status") != "unavailable":
        create_timeline_event(
            db=db,
            case_id=case.id,
            event=f"Dual-Mode Text CBIR search executed (query='{payload.query_text[:60]}', SI={body.get('semantic_score')})",
            performed_by=current_user.id,
            performed_by_role="Cyber Expert",
        )
    return body


# ============================================================
# UNIFIED MULTI-MODAL RETRIEVAL ENDPOINTS
# ============================================================

class MultiModalSearchRequest(BaseModel):
    query_evidence_id: Optional[str] = Field(None, description="Existing case evidence ID to search from")
    target_modality: Optional[str] = Field(None, description="Optional filter: IMAGE, DOCUMENT, SPREADSHEET, EMAIL_LOG, VIDEO, AUDIO, DATABASE, ALL")
    top_k: int = Field(10, ge=1, le=50)


@router.get(
    "/{case_id}/retrieval/eligible",
    status_code=status.HTTP_200_OK,
    summary="List all case evidence items with detected multi-modal retrieval categories",
)
def get_case_retrieval_eligible(
    case_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = authorize_case_access(db, case_id, current_user)
    items = build_case_multimodal_evidence_list(db, case)
    return {
        "case_id": str(case.case_id),
        "total_items": len(items),
        "items": [
            {
                "evidence_id": it["evidence_id"],
                "file_name": it["file_name"],
                "file_type": it["file_type"],
                "category": it["category"],
                "modality": it["modality"],
            }
            for it in items
        ],
    }


@router.post(
    "/{case_id}/retrieval/search",
    status_code=status.HTTP_200_OK,
    summary="Unified Multi-Modal Retrieval using an existing case evidence ID",
)
def search_case_multimodal_by_id(
    case_id: str,
    payload: MultiModalSearchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = authorize_case_access(db, case_id, current_user)
    if not payload.query_evidence_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="query_evidence_id is required.")

    code, body = run_case_multimodal_retrieval(
        db=db,
        case=case,
        query_evidence_id=payload.query_evidence_id,
        target_modality=payload.target_modality,
        top_k=payload.top_k,
    )
    if code != 200:
        raise HTTPException(status_code=code, detail=body.get("detail", "Multi-modal search failed."))
    return body


@router.post(
    "/{case_id}/retrieval/search-upload",
    status_code=status.HTTP_200_OK,
    summary="Unified Multi-Modal Retrieval using an uploaded query evidence file",
)
async def search_case_multimodal_by_upload(
    case_id: str,
    file: UploadFile = File(...),
    target_modality: Optional[str] = Form(None),
    top_k: int = Form(10),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = authorize_case_access(db, case_id, current_user)
    original_name = Path(file.filename or "query.bin").name
    suffix = Path(original_name).suffix.lower()

    tmp_dir = Path(tempfile.mkdtemp(prefix="mm_query_"))
    tmp_path = tmp_dir / f"query{suffix}"
    try:
        with open(tmp_path, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                out.write(chunk)

        code, body = run_case_multimodal_retrieval(
            db=db,
            case=case,
            query_file_path=str(tmp_path),
            query_filename=original_name,
            target_modality=target_modality,
            top_k=top_k,
        )
        if code != 200:
            raise HTTPException(status_code=code, detail=body.get("detail", "Multi-modal upload search failed."))
        return body
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
