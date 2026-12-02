import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

root_dir = Path(__file__).resolve().parent.parent.parent
cbir_dir = root_dir / "ai_modules" / "cbir"
for p in (str(root_dir), str(cbir_dir)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sqlalchemy.orm import Session

from models.case import Case
from models.evidence import Evidence
from models.evidence_hash import EvidenceHash
from services.cbir_integration_service import (
    is_image_evidence_record,
    resolve_evidence_category,
)

from multimodal_extractor import detect_modality, extract_evidence_content
from multimodal_retrieval import _video_cbir_similarity, retrieve_multimodal_evidence
from semantic_score import compute_semantic_score


def build_case_multimodal_evidence_list(db: Session, case: Case) -> List[Dict[str, Any]]:
    records = (
        db.query(Evidence)
        .filter(Evidence.case_id == case.id)
        .order_by(Evidence.id.asc())
        .all()
    )
    ev_ids = [ev.id for ev in records]
    hash_map: Dict[int, str] = {}
    if ev_ids:
        for h in db.query(EvidenceHash).filter(EvidenceHash.evidence_id.in_(ev_ids)).all():
            hash_map[h.evidence_id] = h.current_hash or ""

    case_code = str(case.case_id)
    out: List[Dict[str, Any]] = []
    for ev in records:
        p = Path(ev.file_path or "")
        if not p.is_file():
            continue
        is_img = is_image_evidence_record(ev)
        cat = resolve_evidence_category(case_code, ev) if is_img else (ev.file_type or ev.file_name)
        mod = detect_modality(str(p))
        out.append(
            {
                "evidence_id": str(ev.evidence_id),
                "case_id": case_code,
                "file_name": ev.file_name,
                "file_type": ev.file_type,
                "category": cat,
                "modality": mod,
                "file_path": str(p),
                "sha256_hash": hash_map.get(ev.id, ""),
            }
        )
    return out


def run_case_multimodal_retrieval(
    db: Session,
    case: Case,
    query_evidence_id: Optional[str] = None,
    query_file_path: Optional[str] = None,
    query_filename: Optional[str] = None,
    target_modality: Optional[str] = None,
    top_k: int = 10,
) -> Tuple[int, Dict[str, Any]]:
    case_code = str(case.case_id)
    case_items = build_case_multimodal_evidence_list(db, case)

    if query_evidence_id and not any(it["evidence_id"] == str(query_evidence_id) for it in case_items):
        return 404, {"detail": f"Evidence '{query_evidence_id}' not found in case '{case_code}'."}

    res = retrieve_multimodal_evidence(
        case_id=case_code,
        case_evidence=case_items,
        query_file_path=query_file_path,
        query_evidence_id=query_evidence_id,
        target_modality=target_modality,
        top_k=top_k,
    )
    if query_filename:
        res["query_filename"] = query_filename

    if res.get("status") == "Error":
        return 400, {"detail": res.get("message", "Multi-modal retrieval failed.")}

    return 200, res


def compute_video_keyframe_cbir_si(db: Session, case: Case) -> Dict[str, Dict[str, Any]]:
    """
    Computes genuine CBIR-derived Semantic Intelligence (SI) for VIDEO evidence
    that contains valid extractable keyframes, comparing those keyframes against
    eligible case images and other videos via the existing CBIR engine.
    Videos without readable keyframes (empty/corrupted/0 frames) receive valid=False
    and never receive fabricated scores.
    """
    case_items = build_case_multimodal_evidence_list(db, case)
    video_items = [it for it in case_items if it["modality"] == "VIDEO"]
    if not video_items:
        return {}

    visual_pool: List[Tuple[str, List[Dict[str, Any]]]] = []
    for it in case_items:
        if it["modality"] == "IMAGE":
            ext_img = extract_evidence_content(it["file_path"])
            if ext_img.get("processing_status") == "MEASURED" and ext_img.get("image_features") is not None:
                visual_pool.append((it["evidence_id"], [{"frame_index": 0, "features": ext_img["image_features"]}]))
        elif it["modality"] == "VIDEO":
            ext_vid = extract_evidence_content(it["file_path"])
            if ext_vid.get("processing_status") == "MEASURED" and ext_vid.get("video_keyframes"):
                visual_pool.append((it["evidence_id"], ext_vid["video_keyframes"]))

    results: Dict[str, Dict[str, Any]] = {}
    pool_map = dict(visual_pool)
    for v_it in video_items:
        vid_id = v_it["evidence_id"]
        q_frames = pool_map.get(vid_id)
        if not q_frames:
            results[vid_id] = {"valid": False, "semantic_score": None}
            continue

        scores: List[float] = []
        for other_id, c_frames in visual_pool:
            if other_id == vid_id:
                continue
            sim, _ = _video_cbir_similarity(q_frames, c_frames)
            if sim is not None:
                scores.append(sim)

        if not scores:
            results[vid_id] = {"valid": False, "semantic_score": None}
            continue

        top_scores = sorted(scores, reverse=True)[:5]
        si_val = compute_semantic_score([{"similarity": s} for s in top_scores])
        results[vid_id] = {
            "valid": True,
            "semantic_score": float(si_val),
            "keyframes_count": len(q_frames),
            "candidates_compared": len(scores),
        }

    return results

