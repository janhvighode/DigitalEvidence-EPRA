import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict, Tuple

from sqlalchemy.orm import Session
from sqlalchemy import or_

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from models.case import Case
from models.user import User
from models.evidence import Evidence
from models.evidence_hash import EvidenceHash
from models.epra_result import EPRAResult
from models.possible_entity import PossibleEntity
from models.case_timeline import CaseTimeline


# ============================================
# Get All Completed Reports
# ============================================

def get_completed_reports(db: Session):

    reports = (
        db.query(Case, User.full_name)
        .join(User, Case.investigator_id == User.id)
        .filter(Case.status == "Closed")
        .all()
    )

    result = []

    for case, investigator_name in reports:

        result.append({
            "case_id": case.case_id,
            "title": case.title,
            "investigator_name": investigator_name,
            "priority": case.priority,
            "status": case.status,
            "created_at": case.created_at
        })

    return result


# ============================================
# Get Single Report Details
# ============================================

def get_report_details(db: Session, case_id: int):

    report = (
        db.query(Case, User.full_name)
        .join(User, Case.investigator_id == User.id)
        .filter(Case.id == case_id)
        .first()
    )

    if report is None:
        return None

    case, investigator_name = report

    timeline = (
        db.query(CaseTimeline)
        .filter(CaseTimeline.case_id == case.id)
        .order_by(CaseTimeline.created_at.asc())
        .all()
    )

    timeline_data = []

    for event in timeline:

        timeline_data.append({

            "event": event.event,

            "performed_by_role": event.performed_by_role,

            "created_at": event.created_at

        })

    return {

        "case_id": case.case_id,

        "title": case.title,

        "description": case.description,

        "investigator_name": investigator_name,

        "priority": case.priority,

        "status": case.status,

        "created_at": case.created_at,

        "updated_at": case.updated_at,

        "timeline": timeline_data,

        # Future Integration
        "epra_score": None,
        "cbir_match": None,
        "evidence_count": None,
        "chain_of_custody": None,
        "report_generated": False

    }


# ============================================
# Search Reports
# ============================================

def search_reports(db: Session, keyword: str):

    reports = (
        db.query(Case, User.full_name)
        .join(User, Case.investigator_id == User.id)
        .filter(
            or_(
                Case.title.ilike(f"%{keyword}%"),
                Case.case_id.ilike(f"%{keyword}%")
            )
        )
        .all()
    )

    result = []

    for case, investigator_name in reports:

        result.append({

            "case_id": case.case_id,

            "title": case.title,

            "investigator_name": investigator_name,

            "priority": case.priority,

            "status": case.status,

            "created_at": case.created_at

        })

    return result


def _role_display_name(role_id: int) -> str:
    return {
        1: "Administrator",
        2: "Investigator",
        3: "Cyber Expert",
    }.get(role_id, "Authorized Personnel")


def _format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.2f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def generate_case_pdf_report(
    db: Session,
    case: Case,
    current_user: User,
) -> Tuple[Path, str]:
    """
    Assembles authoritative DB records (Case, Evidence, EvidenceHash, EPRAResult,
    PossibleEntity, CaseTimeline) and generates a formatted forensic PDF report
    using the project's shared ReportLab PDFService.
    """
    from app.services.pdf_service import PDFService

    investigator = (
        db.query(User).filter(User.id == case.investigator_id).first()
        if case.investigator_id
        else None
    )
    evidence_rows = (
        db.query(Evidence)
        .filter(Evidence.case_id == case.id)
        .order_by(Evidence.id.asc())
        .all()
    )
    hash_rows = (
        db.query(EvidenceHash)
        .join(Evidence, EvidenceHash.evidence_id == Evidence.id)
        .filter(Evidence.case_id == case.id)
        .all()
    )
    epra_rows = (
        db.query(EPRAResult)
        .filter(EPRAResult.case_id == case.id)
        .order_by(EPRAResult.rank.asc(), EPRAResult.epra_score.desc())
        .all()
    )
    timeline_rows = (
        db.query(CaseTimeline)
        .filter(CaseTimeline.case_id == case.id)
        .order_by(CaseTimeline.created_at.asc(), CaseTimeline.id.asc())
        .all()
    )
    suspect_rows = (
        db.query(PossibleEntity)
        .filter(PossibleEntity.case_id == case.id)
        .order_by(PossibleEntity.rank.asc())
        .all()
    )

    hash_by_ev_id: Dict[int, EvidenceHash] = {h.evidence_id: h for h in hash_rows}
    ev_by_id: Dict[int, Evidence] = {ev.id: ev for ev in evidence_rows}

    total_bytes = sum(int(ev.file_size or 0) for ev in evidence_rows)
    distinct_types = {str(ev.file_type or "UNKNOWN").upper() for ev in evidence_rows}
    verified_count = 0
    tampered_count = 0
    pending_count = 0
    unknown_count = 0
    latest_upload = "None"

    formatted_evidence = []
    for ev in evidence_rows:
        h_rec = hash_by_ev_id.get(ev.id)
        status_str = (h_rec.integrity_status if h_rec else "NOT_VERIFIED") or "Unknown"
        status_upper = status_str.upper()
        if status_upper in ("MATCH", "VERIFIED", "INTACT"):
            verified_count += 1
        elif status_upper in ("MISMATCH", "TAMPERED"):
            tampered_count += 1
        elif status_upper in ("PENDING", "NOT_VERIFIED"):
            pending_count += 1
        else:
            unknown_count += 1

        up_ts = ev.created_at.strftime("%Y-%m-%d %H:%M") if ev.created_at else "N/A"
        if ev.created_at:
            latest_upload = up_ts

        formatted_evidence.append({
            "evidence_id": ev.evidence_id,
            "original_filename": ev.file_name,
            "file_type": ev.file_type,
            "file_size_bytes": int(ev.file_size or 0),
            "file_size_formatted": _format_bytes(int(ev.file_size or 0)),
            "uploaded_at": up_ts,
            "original_sha256": (h_rec.original_hash or h_rec.sha256_hash) if h_rec else "Not recorded",
            "current_sha256": (h_rec.current_hash or h_rec.sha256_hash) if h_rec else "N/A",
            "verification_status": status_str,
            "verification_timestamp": (
                h_rec.verified_at.strftime("%Y-%m-%d %H:%M")
                if h_rec and h_rec.verified_at
                else "N/A"
            ),
        })

    formatted_timeline = []
    for idx, t in enumerate(timeline_rows, start=1):
        ts_str = t.created_at.strftime("%Y-%m-%d %H:%M") if t.created_at else "N/A"
        formatted_timeline.append({
            "step": idx,
            "timestamp": ts_str,
            "timestamp_formatted": ts_str,
            "event_type": t.event or "Timeline Event",
            "actor": t.performed_by_role or "Authorized User",
            "result": "RECORDED",
            "details": t.event or "",
        })

    formatted_epra = []
    for epra in epra_rows:
        ev = ev_by_id.get(epra.evidence_id)
        si_str = f"{epra.semantic_intelligence:.4f}" if epra.semantic_intelligence is not None else "PENDING"
        ar_str = f"{epra.authenticity_risk:.3f}" if epra.authenticity_risk is not None else "N/A"
        ci_str = f"{epra.context_intelligence:.3f}" if epra.context_intelligence is not None else "N/A"
        bi_str = f"{epra.behaviour_intelligence:.3f}" if epra.behaviour_intelligence is not None else "N/A"
        ii_str = f"{epra.investigative_intelligence:.3f}" if epra.investigative_intelligence is not None else "N/A"
        ipi_str = f"{epra.ipi:.4f}" if epra.ipi is not None else "N/A"
        formatted_epra.append({
            "evidence_id": ev.evidence_id if ev else str(epra.evidence_id),
            "priority_rank": epra.rank or "-",
            "priority_score": epra.epra_score,
            "status": f"{epra.priority or 'N/A'} ({epra.analysis_status})",
            "provenance_source": f"EPRA v2 | SI: {si_str} [{epra.semantic_status}]",
            "notes": f"IPI={ipi_str} | AR={ar_str}, CI={ci_str}, BI={bi_str}, II={ii_str}",
        })

    formatted_suspects = []
    for s in suspect_rows:
        linked_ids = [
            link.evidence.evidence_id
            for link in (s.evidence_links or [])
            if link.evidence is not None
        ]
        formatted_suspects.append({
            "suspect_id": s.suspect_id,
            "name": s.suspect_name,
            "role_or_relation": s.entity_type,
            "externally_supplied_ranking": s.rank,
            "linked_evidence_ids": linked_ids,
            "notes": f"Total EPRA Score: {s.total_epra_score:.2f} | Evidence Links: {s.linked_evidence_count}",
        })

    now_dt = datetime.now()
    report_id = f"RPT-{case.case_id}-{now_dt.strftime('%Y%m%d%H%M%S')}"
    report_data = {
        "report_id": report_id,
        "case_id": case.case_id,
        "case_title": case.title,
        "crime_type": f"Priority: {case.priority} | Status: {case.status}",
        "department": "Digital Forensics & Cyber Cell",
        "report_type": "Comprehensive Digital Evidence Forensic Report",
        "investigator_name": investigator.full_name if investigator else current_user.full_name,
        "investigator_role": _role_display_name(current_user.role_id),
        "generated_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "selected_sections": [
            "metadata_summary",
            "evidence_details",
            "hash_verification",
            "timeline",
            "suspect_summary",
            "epra_analysis",
        ],
        "evidence_summary": {
            "total_evidence": len(evidence_rows),
            "total_size_formatted": _format_bytes(total_bytes),
            "distinct_file_types": len(distinct_types),
            "integrity_verified": verified_count,
            "integrity_tampered": tampered_count,
            "integrity_pending": pending_count,
            "integrity_unknown": unknown_count,
            "latest_upload": latest_upload,
        },
        "evidence_records": formatted_evidence,
        "timeline": formatted_timeline,
        "suspect_records": formatted_suspects,
        "epra_analysis": formatted_epra,
    }

    output_dir = Path(tempfile.gettempdir()) / "digitalevidence_reports"
    pdf_path_str = PDFService.generate_pdf(
        report_data=report_data,
        output_directory=output_dir,
        is_draft=False,
    )
    pdf_path = Path(pdf_path_str)
    download_filename = f"DigitalEvidence_Report_{case.case_id}.pdf"
    return pdf_path, download_filename