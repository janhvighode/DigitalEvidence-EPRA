"""
cbir_integration_service.py

Shared integration bridge connecting the FastAPI backend's case-scoped Evidence
records with Member 3's CBIR module and Member 4/Janhvi's EPRA V2 engine.
"""

import math
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CBIR_DIR = PROJECT_ROOT / "ai_modules" / "cbir"
REL_DIR = PROJECT_ROOT / "ai_modules" / "relationship_graph"

for p in [str(PROJECT_ROOT), str(CBIR_DIR), str(REL_DIR)]:
    if p not in sys.path:
        sys.path.insert(0, p)

from models.case import Case
from models.evidence import Evidence
from models.evidence_hash import EvidenceHash

from ai_modules.epra_v2.intelligence.evidence_classifier import EvidenceClassifier
from cbir_service import (
    FORENSIC_NOTICE,
    compute_case_image_semantic_scores,
    run_cbir,
)
from cbir_config import DEFAULT_TOP_K, SUPPORTED_EXTENSIONS
from clip_semantic_search import (
    CLIPBackendUnavailableError,
    get_clip_status,
    get_or_extract_clip_embedding,
    search_images_by_semantic_text,
)
from duplicate_detector import process_duplicate_results
from feature_database import (
    get_evidence as get_cbir_evidence,
    insert_feature,
    normalize_category,
)
from feature_extractor import get_or_extract_features
from image_search import format_search_results, search_similar_images
from preprocessing import validate_image_file
from semantic_score import compute_evidence_semantic_score


def is_image_evidence_record(ev: Evidence) -> bool:
    """
    Determine whether a backend Evidence row represents an eligible image file.
    """
    ext = Path(ev.file_name or "").suffix.lower()
    if ext in SUPPORTED_EXTENSIONS:
        return True
    if EvidenceClassifier.classify(ev.file_name or "") == "IMAGE":
        return True
    ftype = str(ev.file_type or "").strip().lower()
    return ftype in ("image", "jpeg image", "png image", "gif image", "bmp image", "tiff image", "webp image")


def resolve_evidence_category(
    case_id: str,
    ev: Evidence,
    explicit_category: Optional[str] = None,
) -> str:
    """
    Resolve evidence category from explicit input, CBIR feature_database, or path/type.
    """
    if explicit_category and str(explicit_category).strip():
        return normalize_category(explicit_category, ev.file_path)

    try:
        cbir_rec = get_cbir_evidence(str(case_id), str(ev.evidence_id))
        if cbir_rec and cbir_rec.get("category"):
            return normalize_category(cbir_rec["category"], ev.file_path)
    except Exception:
        pass

    return normalize_category(ev.file_type, ev.file_path)


def register_uploaded_image_in_cbir(
    case_id: str,
    evidence: Evidence,
    sha256_hash: Optional[str] = None,
    category: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Validate an uploaded image and extract + persist its CBIR features
    without modifying the original uploaded file on disk.
    """
    if not is_image_evidence_record(evidence):
        return {"indexed": False, "reason": "Non-image evidence"}

    img_path = evidence.file_path
    is_valid, err = validate_image_file(img_path)
    if not is_valid:
        return {"indexed": False, "reason": err or "Invalid image file"}

    norm_cat = resolve_evidence_category(case_id, evidence, explicit_category=category)
    features, feature_path, feat_err = get_or_extract_features(
        image_path=img_path,
        case_id=str(case_id),
        evidence_id=str(evidence.evidence_id),
        category=norm_cat,
        expected_sha256=sha256_hash,
        description=evidence.file_name,
        persist=True,
    )
    if features is None:
        return {"indexed": False, "reason": feat_err or "Feature extraction failed"}

    clip_path = None
    clip_indexed = False
    try:
        clip_emb, clip_path, _, _ = get_or_extract_clip_embedding(
            image_path=img_path,
            case_id=str(case_id),
            evidence_id=str(evidence.evidence_id),
            persist=True,
        )
        clip_indexed = clip_emb is not None
    except (CLIPBackendUnavailableError, Exception):
        clip_indexed = False
        clip_path = None

    return {
        "indexed": True,
        "category": norm_cat,
        "feature_path": feature_path,
        "clip_indexed": clip_indexed,
        "clip_feature_path": clip_path,
    }


def build_case_image_evidence_list(
    db: Session,
    case: Case,
) -> List[Dict[str, Any]]:
    """
    Build the strictly case-isolated list of eligible image evidence items
    for a backend Case (across all image categories).
    """
    rows = (
        db.query(Evidence, EvidenceHash)
        .outerjoin(EvidenceHash, Evidence.id == EvidenceHash.evidence_id)
        .filter(Evidence.case_id == case.id)
        .order_by(Evidence.id.asc())
        .all()
    )

    items: List[Dict[str, Any]] = []
    for ev, h_rec in rows:
        if not is_image_evidence_record(ev):
            continue

        cbir_rec = None
        try:
            cbir_rec = get_cbir_evidence(str(case.case_id), str(ev.evidence_id))
        except Exception:
            cbir_rec = None

        norm_cat = resolve_evidence_category(str(case.case_id), ev)
        items.append(
            {
                "evidence_id": str(ev.evidence_id),
                "db_id": ev.id,
                "case_id": str(case.case_id),
                "file_name": ev.file_name,
                "image_path": ev.file_path,
                "category": norm_cat,
                "sha256_hash": (h_rec.current_hash if h_rec else None) or (cbir_rec.get("sha256_hash") if cbir_rec else None),
                "feature_path": cbir_rec.get("feature_path") if cbir_rec else None,
                "clip_feature_path": cbir_rec.get("clip_feature_path") if cbir_rec else None,
                "description": ev.file_name,
                "preview_url": f"/cases/{case.case_id}/evidence/{ev.evidence_id}/preview",
            }
        )

    return items


def validate_semantic_score(score: Any) -> Optional[float]:
    """
    Validate that a CBIR semantic_score is numeric, finite, and within [0.0, 1.0].
    """
    if score is None:
        return None
    try:
        val = float(score)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val):
        return None
    return round(max(0.0, min(1.0, val)), 4)


def run_case_cbir_for_evidence(
    db: Session,
    case: Case,
    query_evidence_id: str,
    top_k: int = DEFAULT_TOP_K,
) -> Tuple[int, Dict[str, Any]]:
    """
    Run case-isolated CBIR comparison for an existing evidence item in `case`.
    Returns (http_status_code, response_dict).
    """
    clean_q_id = str(query_evidence_id).strip()
    ev = (
        db.query(Evidence)
        .filter(Evidence.case_id == case.id, Evidence.evidence_id.ilike(clean_q_id))
        .first()
    )
    if not ev:
        return 404, {"detail": f"Evidence '{query_evidence_id}' not found in case '{case.case_id}'."}

    if not is_image_evidence_record(ev):
        return 400, {"detail": "CBIR comparison is available only for image evidence."}

    is_valid, err = validate_image_file(ev.file_path)
    if not is_valid:
        return 400, {"detail": err or f"Invalid or corrupted image evidence: {ev.file_name}"}

    case_images = build_case_image_evidence_list(db, case)
    cbir_res = run_cbir(
        case_id=str(case.case_id),
        evidence_id=str(ev.evidence_id),
        top_k=top_k,
        case_evidence=case_images,
    )

    if cbir_res.get("status") == "Error":
        return 400, {"detail": cbir_res.get("message", "CBIR processing failed.")}

    preview_by_id = {item["evidence_id"]: item["preview_url"] for item in case_images}
    matches_out = _format_backend_matches(cbir_res.get("matches", []), preview_by_id)

    return 200, {
        "status": cbir_res.get("status", "Success"),
        "mode": "image_based",
        "retrieval_method": "CBIR 110,464-dim Multi-Signal Fusion (Edge+ORB+Hist+Gray)",
        "message": (
            f"CBIR comparison completed against {cbir_res.get('candidates_compared', 0)} eligible images."
            if cbir_res.get("candidates_compared", 0) > 0
            else "No other eligible image evidence is available in this case for comparison."
        ),
        "case_id": str(case.case_id),
        "query_evidence_id": str(ev.evidence_id),
        "query_filename": ev.file_name,
        "query_category": cbir_res.get("query_category"),
        "query_preview_url": f"/cases/{case.case_id}/evidence/{ev.evidence_id}/preview",
        "eligible_image_count": len(case_images),
        "candidates_compared": cbir_res.get("candidates_compared", 0),
        "semantic_score": validate_semantic_score(cbir_res.get("semantic_score")),
        "matches": matches_out,
        "forensic_notice": FORENSIC_NOTICE,
    }


def run_case_cbir_for_uploaded_query(
    db: Session,
    case: Case,
    temp_image_path: str,
    query_filename: str,
    query_category: Optional[str] = None,
    top_k: int = DEFAULT_TOP_K,
) -> Tuple[int, Dict[str, Any]]:
    """
    Run case-isolated CBIR comparison for an investigator-uploaded query image
    without overwriting or altering stored case evidence.
    """
    is_valid, err = validate_image_file(temp_image_path)
    if not is_valid:
        return 400, {"detail": err or f"Invalid or corrupted query image: {query_filename}"}

    case_images = build_case_image_evidence_list(db, case)
    q_cat = normalize_category(query_category, query_filename)

    if not case_images:
        return 200, {
            "status": "no_candidates",
            "message": "No stored image evidence is available in this case for comparison.",
            "case_id": str(case.case_id),
            "query_evidence_id": f"QUERY_{Path(query_filename).stem}",
            "query_filename": query_filename,
            "query_category": q_cat,
            "query_preview_url": None,
            "eligible_image_count": 0,
            "candidates_compared": 0,
            "semantic_score": 0.0,
            "matches": [],
            "forensic_notice": FORENSIC_NOTICE,
        }

    raw_matches = search_similar_images(
        query_image_path=temp_image_path,
        case_evidence=case_images,
        top_k=None,
        case_id=str(case.case_id),
        query_evidence_id=None,
    )
    formatted = format_search_results(raw_matches)
    all_matches = process_duplicate_results(formatted)
    candidates_compared = len(all_matches)
    si_score = compute_evidence_semantic_score(
        matches=all_matches,
        candidates_compared=candidates_compared,
        query_valid=True,
    )

    k_limit = max(1, min(int(top_k or DEFAULT_TOP_K), 50))
    sliced = all_matches[:k_limit]
    preview_by_id = {item["evidence_id"]: item["preview_url"] for item in case_images}
    matches_out = _format_backend_matches(sliced, preview_by_id)

    return 200, {
        "status": "Success" if candidates_compared > 0 else "no_candidates",
        "mode": "image_based",
        "retrieval_method": "CBIR 110,464-dim Multi-Signal Fusion (Edge+ORB+Hist+Gray)",
        "message": f"CBIR comparison completed against {candidates_compared} eligible case images.",
        "case_id": str(case.case_id),
        "query_evidence_id": f"QUERY_{Path(query_filename).stem}",
        "query_filename": query_filename,
        "query_category": q_cat,
        "query_preview_url": None,
        "eligible_image_count": len(case_images),
        "candidates_compared": candidates_compared,
        "semantic_score": validate_semantic_score(si_score),
        "matches": matches_out,
        "forensic_notice": FORENSIC_NOTICE,
    }


def get_case_cbir_capabilities(db: Session, case: Case) -> Dict[str, Any]:
    """Return case image count and live Dual-Mode CBIR backend availability."""
    case_images = build_case_image_evidence_list(db, case)
    clip_info = get_clip_status()
    return {
        "case_id": str(case.case_id),
        "eligible_image_count": len(case_images),
        "mode_a_image_based": {
            "available": True,
            "retrieval_method": "CBIR 110,464-dim Multi-Signal Fusion (Edge+ORB+Hist+Gray)",
        },
        "mode_b_text_based": clip_info,
    }


def run_case_cbir_text_search(
    db: Session,
    case: Case,
    query_text: str,
    top_k: int = DEFAULT_TOP_K,
    category_filter: Optional[str] = None,
) -> Tuple[int, Dict[str, Any]]:
    """
    Mode B: Natural-language semantic text-to-image CBIR search strictly within `case`.
    Uses CLIP joint embeddings without falling back to keyword-only matching.
    """
    clean_query = str(query_text or "").strip()
    if not clean_query:
        return 400, {"detail": "Natural-language query_text must not be empty."}

    case_images = build_case_image_evidence_list(db, case)
    preview_by_id = {item["evidence_id"]: item["preview_url"] for item in case_images}

    res = search_images_by_semantic_text(
        case_id=str(case.case_id),
        query_text=clean_query,
        case_evidence=case_images,
        top_k=top_k,
        category_filter=category_filter,
    )
    if res.get("status") == "Error":
        return 400, {"detail": res.get("message", "Invalid text CBIR query.")}

    for item in res.get("matches", []):
        ev_id = str(item.get("evidence_id") or "")
        item["preview_url"] = preview_by_id.get(ev_id)

    res["mode"] = "text_based"
    res["eligible_image_count"] = len(case_images)
    res["semantic_score"] = validate_semantic_score(res.get("semantic_score"))
    return 200, res


def compute_epra_cbir_inputs_for_case(
    db: Session,
    case: Case,
    top_k: int = DEFAULT_TOP_K,
) -> Dict[str, Dict[str, Any]]:
    """
    Compute actual CBIR semantic_score (SI) for every image evidence item
    in the given case so EPRA automatically receives genuine SI inputs.
    """
    case_images = build_case_image_evidence_list(db, case)
    if not case_images:
        return {}

    raw_by_id = compute_case_image_semantic_scores(
        case_id=str(case.case_id),
        case_evidence=case_images,
        top_k=top_k,
    )
    preview_by_id = {item["evidence_id"]: item["preview_url"] for item in case_images}

    output: Dict[str, Dict[str, Any]] = {}
    for ev_id, cbir_res in raw_by_id.items():
        si_val = validate_semantic_score(cbir_res.get("semantic_score"))
        output[ev_id] = {
            "semantic_score": si_val,
            "valid": si_val is not None and cbir_res.get("status") != "Error",
            "status": cbir_res.get("status"),
            "message": cbir_res.get("message"),
            "query_category": cbir_res.get("query_category"),
            "candidates_compared": cbir_res.get("candidates_compared", 0),
            "matches": _format_backend_matches(cbir_res.get("matches", []), preview_by_id),
        }

    return output


def _format_backend_matches(
    matches: List[Dict[str, Any]],
    preview_by_id: Dict[str, str],
) -> List[Dict[str, Any]]:
    formatted: List[Dict[str, Any]] = []
    for m in matches:
        c_id = str(m.get("candidate_evidence_id", m.get("evidence_id", "")))
        vis = float(m.get("visual_similarity_score", m.get("similarity", 0.0)))
        sem = float(m.get("semantic_score", vis))
        cls_label = str(m.get("classification", "No Significant Visual Match"))
        formatted.append(
            {
                "rank": int(m.get("rank", len(formatted) + 1)),
                "evidence_id": c_id,
                "candidate_evidence_id": c_id,
                "file_name": str(m.get("candidate_filename", m.get("filename_or_name", c_id))),
                "category": normalize_category(m.get("category"), m.get("image_path")),
                "similarity": round(vis, 4),
                "visual_similarity_score": round(vis, 4),
                "relevance_score": round(vis, 4),
                "relevance_percentage": round(vis * 100.0, 2),
                "similarity_percentage": round(vis * 100.0, 2),
                "semantic_score": round(sem, 4),
                "classification": cls_label,
                "retrieval_method": "CBIR 110,464-dim Multi-Signal Fusion",
                "status": "Duplicate Candidate" if (m.get("sha256_exact_duplicate") or vis >= 0.93) else cls_label,
                "confidence_level": str(m.get("confidence_level", "Low")),
                "sha256_exact_duplicate": bool(m.get("sha256_exact_duplicate", False)),
                "verification_required": bool(m.get("verification_required", True)),
                "edge_similarity": float(m.get("edge_similarity", 0.0)),
                "orb_similarity": float(m.get("orb_similarity", 0.0)),
                "color_similarity": float(m.get("color_similarity", 0.0)),
                "grayscale_similarity": float(m.get("grayscale_similarity", 0.0)),
                "preview_url": preview_by_id.get(c_id),
                "reason": str(m.get("reason", "")),
                "explanation": str(m.get("reason", "")),
            }
        )
    return formatted
