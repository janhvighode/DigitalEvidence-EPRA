# ============================================================
# Digital Evidence EPRA
# Module : Multi-Modal Evidence Retrieval Engine
# File   : multimodal_retrieval.py
# Purpose: Unified case-isolated similarity search & ranking
#          across Images (CBIR), Video Keyframes (CBIR),
#          Documents, Spreadsheets, Emails/Logs, Audio
#          Spectral Features, SQLite Databases, and Safe
#          Binary Signature Analysis.
# ============================================================

import collections
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from hash_verifier import compute_sha256
from multimodal_extractor import detect_modality, extract_evidence_content
from similarity import classify_match, compute_multi_signal_similarity

TOKEN_RE = re.compile(r"\b[a-zA-Z0-9_@.:-]{2,}\b")


def _cosine_tfidf(text_a: str, text_b: str) -> Tuple[float, List[str]]:
    if not text_a or not text_b:
        return 0.0, []
    tokens_a = [t.lower() for t in TOKEN_RE.findall(text_a)]
    tokens_b = [t.lower() for t in TOKEN_RE.findall(text_b)]
    if not tokens_a or not tokens_b:
        return 0.0, []

    tf_a = collections.Counter(tokens_a)
    tf_b = collections.Counter(tokens_b)
    vocab = set(tf_a.keys()) | set(tf_b.keys())

    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    shared: List[Tuple[float, str]] = []
    for term in vocab:
        df = (1 if term in tf_a else 0) + (1 if term in tf_b else 0)
        idf = math.log(3.0 / (1.0 + df)) + 1.0
        wa = (1.0 + math.log(tf_a[term])) * idf if tf_a[term] > 0 else 0.0
        wb = (1.0 + math.log(tf_b[term])) * idf if tf_b[term] > 0 else 0.0
        dot += wa * wb
        norm_a += wa * wa
        norm_b += wb * wb
        if wa > 0 and wb > 0:
            shared.append((wa * wb, term))

    if norm_a <= 0 or norm_b <= 0:
        return 0.0, []
    sim = max(0.0, min(1.0, dot / (math.sqrt(norm_a) * math.sqrt(norm_b))))
    shared.sort(reverse=True)
    return round(sim, 4), [t for _, t in shared[:8]]


def _entity_overlap_score(ent_a: Dict[str, List[str]], ent_b: Dict[str, List[str]]) -> Tuple[float, List[str]]:
    set_a = set(ent_a.get("emails", []) + ent_a.get("ips", []) + ent_a.get("wallets", []))
    set_b = set(ent_b.get("emails", []) + ent_b.get("ips", []) + ent_b.get("wallets", []))
    if not set_a or not set_b:
        return 0.0, []
    inter = sorted(set_a & set_b)
    union = set_a | set_b
    return round(len(inter) / float(len(union)), 4), inter


def _spreadsheet_structural_overlap(meta_a: Dict[str, Any], meta_b: Dict[str, Any]) -> Tuple[float, List[str]]:
    keys_a = set(
        [s.lower() for s in meta_a.get("sheet_names", [])]
        + [h.lower() for h in meta_a.get("headers", [])]
        + [f.lower() for f in meta_a.get("formulas", [])]
    )
    keys_b = set(
        [s.lower() for s in meta_b.get("sheet_names", [])]
        + [h.lower() for h in meta_b.get("headers", [])]
        + [f.lower() for f in meta_b.get("formulas", [])]
    )
    if not keys_a or not keys_b:
        return 0.0, []
    inter = sorted(keys_a & keys_b)
    return round(len(inter) / float(len(keys_a | keys_b)), 4), inter[:6]


def _video_cbir_similarity(
    frames_a: List[Dict[str, Any]],
    frames_b: List[Dict[str, Any]],
) -> Tuple[Optional[float], Dict[str, Any]]:
    if not frames_a or not frames_b:
        return None, {}

    best_score = -1.0
    best_pair = (0, 0)
    per_query_best: List[float] = []

    for fa in frames_a:
        local_best = 0.0
        for fb in frames_b:
            sc_val, _ = compute_multi_signal_similarity(fa["features"], fb["features"])
            sc = float(sc_val)
            if sc > local_best:
                local_best = sc
            if sc > best_score:
                best_score = sc
                best_pair = (fa["frame_index"], fb["frame_index"])
        per_query_best.append(local_best)

    top_sorted = sorted(per_query_best, reverse=True)
    mean_top = sum(top_sorted[:2]) / float(min(len(top_sorted), 2))
    fused = round(max(0.0, min(1.0, 0.7 * best_score + 0.3 * mean_top)), 4)
    return fused, {
        "best_frame_similarity": round(best_score, 4),
        "best_frame_pair": best_pair,
    }


def _audio_spectral_cosine(vec_a: Optional[np.ndarray], vec_b: Optional[np.ndarray]) -> Optional[float]:
    if vec_a is None or vec_b is None or vec_a.size != vec_b.size or vec_a.size == 0:
        return None
    denom = float(np.linalg.norm(vec_a) * np.linalg.norm(vec_b))
    if denom <= 1e-12:
        return None
    cos_val = float(np.dot(vec_a, vec_b) / denom)
    return round(max(0.0, min(1.0, cos_val)), 4)


def compare_extracted_items(
    query_info: Dict[str, Any],
    cand_info: Dict[str, Any],
    query_sha: str = "",
    cand_sha: str = "",
) -> Dict[str, Any]:
    q_mod = query_info.get("modality", "UNKNOWN")
    c_mod = cand_info.get("modality", "UNKNOWN")
    c_stat = cand_info.get("processing_status", "NOT_APPLICABLE")

    non_ok = {"CORRUPTED", "EMPTY", "PASSWORD_PROTECTED", "UNSUPPORTED_BINARY", "PENDING", "NOT_APPLICABLE"}
    exact_dup = bool(query_sha and cand_sha and query_sha == cand_sha)

    if c_stat in non_ok:
        if exact_dup:
            return {
                "similarity_score": 1.0,
                "matching_method": "EXACT_FILE_DUPLICATE",
                "calibration_group": "exact_hash",
                "same_modality_comparable": True,
                "processing_status": "MEASURED",
                "sha256_exact_duplicate": True,
                "explanation": "Bit-for-bit identical SHA-256 hash match verified.",
            }
        return {
            "similarity_score": None,
            "matching_method": "BINARY_METADATA_SIGNATURE" if c_mod == "BINARY" else f"{c_mod}_UNAVAILABLE",
            "calibration_group": "unscored",
            "same_modality_comparable": False,
            "processing_status": c_stat,
            "sha256_exact_duplicate": False,
            "explanation": cand_info.get("error") or f"Candidate cannot be scored for content similarity ({c_stat}).",
        }

    if q_mod in ("IMAGE", "VIDEO") and c_mod in ("IMAGE", "VIDEO"):
        q_frames = (
            [{"frame_index": 0, "features": query_info["image_features"]}]
            if q_mod == "IMAGE" and query_info.get("image_features") is not None
            else query_info.get("video_keyframes", [])
        )
        c_frames = (
            [{"frame_index": 0, "features": cand_info["image_features"]}]
            if c_mod == "IMAGE" and cand_info.get("image_features") is not None
            else cand_info.get("video_keyframes", [])
        )
        if q_mod == "IMAGE" and c_mod == "IMAGE" and q_frames and c_frames:
            sc_val, cbir_res = compute_multi_signal_similarity(q_frames[0]["features"], c_frames[0]["features"])
            sc = 1.0 if exact_dup else float(sc_val)
            cls_label = classify_match(sc, is_exact_hash_match=exact_dup)
            return {
                "similarity_score": round(sc, 4),
                "matching_method": "EXACT_FILE_DUPLICATE" if exact_dup else "IMAGE_CBIR_FUSION",
                "calibration_group": "cbir_visual_0_1",
                "same_modality_comparable": True,
                "processing_status": "MEASURED",
                "sha256_exact_duplicate": exact_dup,
                "explanation": f"{cls_label} via CBIR multi-signal comparison (edge={cbir_res.get('edge_similarity')}, orb={cbir_res.get('orb_similarity')}, hist={cbir_res.get('hist_similarity')}, gray={cbir_res.get('gray_similarity')}).",
            }
        v_score, v_meta = _video_cbir_similarity(q_frames, c_frames)
        if v_score is not None:
            return {
                "similarity_score": 1.0 if exact_dup else v_score,
                "matching_method": "EXACT_FILE_DUPLICATE" if exact_dup else "VIDEO_KEYFRAME_CBIR",
                "calibration_group": "cbir_visual_0_1",
                "same_modality_comparable": True,
                "processing_status": "MEASURED",
                "sha256_exact_duplicate": exact_dup,
                "explanation": f"Video keyframe CBIR comparison across sampled frames (best_frame_pair={v_meta.get('best_frame_pair')}, best_sim={v_meta.get('best_frame_similarity')}).",
            }

    if q_mod == "AUDIO" and c_mod == "AUDIO":
        spec_sim = _audio_spectral_cosine(query_info.get("audio_features"), cand_info.get("audio_features"))
        tr_sim, shared_tr = _cosine_tfidf(query_info.get("text", ""), cand_info.get("text", ""))
        has_both_transcripts = bool(query_info.get("text") and cand_info.get("text"))
        if spec_sim is not None and has_both_transcripts:
            score = 1.0 if exact_dup else round(0.5 * spec_sim + 0.5 * tr_sim, 4)
            return {
                "similarity_score": score,
                "matching_method": "AUDIO_SPECTRAL_AND_TRANSCRIPT",
                "calibration_group": "audio_spectral_0_1",
                "same_modality_comparable": True,
                "processing_status": "MEASURED",
                "sha256_exact_duplicate": exact_dup,
                "explanation": f"Acoustic spectral cosine={spec_sim} and transcript TF-IDF={tr_sim} (shared={shared_tr}).",
            }
        if spec_sim is not None:
            return {
                "similarity_score": 1.0 if exact_dup else spec_sim,
                "matching_method": "EXACT_FILE_DUPLICATE" if exact_dup else "AUDIO_SPECTRAL_COSINE",
                "calibration_group": "audio_spectral_0_1",
                "same_modality_comparable": True,
                "processing_status": "MEASURED",
                "sha256_exact_duplicate": exact_dup,
                "explanation": f"Acoustic PCM spectral/envelope cosine similarity={spec_sim}.",
            }
        if has_both_transcripts:
            return {
                "similarity_score": 1.0 if exact_dup else tr_sim,
                "matching_method": "AUDIO_TRANSCRIPT_TFIDF",
                "calibration_group": "text_tfidf_entity_0_1",
                "same_modality_comparable": True,
                "processing_status": "MEASURED",
                "sha256_exact_duplicate": exact_dup,
                "explanation": f"Transcript TF-IDF similarity={tr_sim} (shared terms: {shared_tr}).",
            }

    q_text = query_info.get("text", "")
    c_text = cand_info.get("text", "")
    if q_text and c_text:
        text_sim, shared_terms = _cosine_tfidf(q_text, c_text)
        ent_sim, shared_entities = _entity_overlap_score(
            query_info.get("entities", {}), cand_info.get("entities", {})
        )

        if q_mod == "SPREADSHEET" and c_mod == "SPREADSHEET":
            struct_sim, shared_struct = _spreadsheet_structural_overlap(
                query_info.get("structured_metadata", {}),
                cand_info.get("structured_metadata", {}),
            )
            score = 1.0 if exact_dup else round(0.75 * text_sim + 0.25 * struct_sim, 4)
            return {
                "similarity_score": score,
                "matching_method": "EXACT_FILE_DUPLICATE" if exact_dup else "STRUCTURED_SPREADSHEET_SIMILARITY",
                "calibration_group": "text_tfidf_entity_0_1",
                "same_modality_comparable": True,
                "processing_status": "MEASURED",
                "sha256_exact_duplicate": exact_dup,
                "explanation": f"Spreadsheet content cosine={text_sim}, sheet/header/formula overlap={struct_sim} (shared_struct={shared_struct}, terms={shared_terms[:5]}).",
            }

        if q_mod in ("EMAIL_LOG", "DOCUMENT") and c_mod in ("EMAIL_LOG", "DOCUMENT"):
            score = 1.0 if exact_dup else (round(0.75 * text_sim + 0.25 * ent_sim, 4) if shared_entities else text_sim)
            method = "EMAIL_LOG_ENTITY_TEXT" if ("EMAIL_LOG" in (q_mod, c_mod)) else "TFIDF_COSINE_TEXT"
            return {
                "similarity_score": score,
                "matching_method": "EXACT_FILE_DUPLICATE" if exact_dup else method,
                "calibration_group": "text_tfidf_entity_0_1",
                "same_modality_comparable": True,
                "processing_status": "MEASURED",
                "sha256_exact_duplicate": exact_dup,
                "explanation": f"Text TF-IDF cosine={text_sim}" + (f", shared entities={shared_entities}" if shared_entities else f", shared terms={shared_terms[:5]}") + ".",
            }

        if "DATABASE" in (q_mod, c_mod):
            score = 1.0 if exact_dup else (round(0.75 * text_sim + 0.25 * ent_sim, 4) if shared_entities else text_sim)
            return {
                "similarity_score": score,
                "matching_method": "EXACT_FILE_DUPLICATE" if exact_dup else "DATABASE_SCHEMA_CONTENT",
                "calibration_group": "text_tfidf_entity_0_1",
                "same_modality_comparable": q_mod == c_mod,
                "processing_status": "MEASURED",
                "sha256_exact_duplicate": exact_dup,
                "explanation": f"Database schema/content TF-IDF cosine={text_sim} (shared terms={shared_terms[:5]}).",
            }

        score = 1.0 if exact_dup else (round(0.75 * text_sim + 0.25 * ent_sim, 4) if shared_entities else text_sim)
        return {
            "similarity_score": score,
            "matching_method": "CROSS_MODAL_TFIDF_TEXT",
            "calibration_group": "text_tfidf_entity_0_1",
            "same_modality_comparable": False,
            "processing_status": "MEASURED",
            "sha256_exact_duplicate": exact_dup,
            "explanation": f"Cross-modal text TF-IDF={text_sim} (shared terms={shared_terms[:5]}).",
        }

    if exact_dup:
        return {
            "similarity_score": 1.0,
            "matching_method": "EXACT_FILE_DUPLICATE",
            "calibration_group": "exact_hash",
            "same_modality_comparable": True,
            "processing_status": "MEASURED",
            "sha256_exact_duplicate": True,
            "explanation": "Bit-for-bit identical SHA-256 hash match verified.",
        }

    return {
        "similarity_score": None,
        "matching_method": "MODALITY_INCOMPATIBLE",
        "calibration_group": "unscored",
        "same_modality_comparable": False,
        "processing_status": "NOT_APPLICABLE",
        "sha256_exact_duplicate": False,
        "explanation": f"No comparable feature space between query modality ({q_mod}) and candidate ({c_mod}).",
    }


def retrieve_multimodal_evidence(
    case_id: str,
    case_evidence: List[Dict[str, Any]],
    query_file_path: Optional[str] = None,
    query_evidence_id: Optional[str] = None,
    target_modality: Optional[str] = None,
    top_k: int = 10,
) -> Dict[str, Any]:
    if not case_id or not str(case_id).strip():
        return {
            "status": "Error",
            "message": "case_id is mandatory for multi-modal retrieval.",
            "case_id": None,
            "results": [],
        }

    case_code = str(case_id).strip()
    top_k = max(1, min(int(top_k or 10), 50))

    if query_evidence_id and not query_file_path:
        q_item = next(
            (ev for ev in case_evidence if str(ev.get("evidence_id")) == str(query_evidence_id)),
            None,
        )
        if not q_item:
            return {
                "status": "Error",
                "message": f"Evidence '{query_evidence_id}' not found in case '{case_code}'.",
                "case_id": case_code,
                "results": [],
            }
        query_file_path = q_item.get("file_path") or q_item.get("image_path")

    if not query_file_path:
        return {
            "status": "Error",
            "message": "Valid query_file_path or query_evidence_id is required.",
            "case_id": case_code,
            "results": [],
        }

    query_info = extract_evidence_content(query_file_path)
    query_sha = compute_sha256(query_file_path) if Path(query_file_path).is_file() else ""
    q_status = query_info.get("processing_status", "NOT_APPLICABLE")

    if q_status in ("CORRUPTED", "EMPTY", "PASSWORD_PROTECTED", "UNSUPPORTED_BINARY", "PENDING") and not query_info.get("text") and not query_info.get("video_keyframes") and query_info.get("audio_features") is None and query_info.get("image_features") is None:
        return {
            "status": q_status,
            "message": query_info.get("error") or f"Query file cannot be analyzed ({q_status}).",
            "case_id": case_code,
            "query_evidence_id": query_evidence_id,
            "query_filename": Path(query_file_path).name,
            "query_modality": query_info.get("modality"),
            "query_processing_status": q_status,
            "query_metadata": query_info.get("structured_metadata", {}),
            "results": [],
        }

    scored_results: List[Dict[str, Any]] = []
    unscored_results: List[Dict[str, Any]] = []
    target_mod_upper = str(target_modality).strip().upper() if target_modality else None

    for ev in case_evidence:
        ev_case = ev.get("case_id")
        if ev_case is not None and str(ev_case).strip() != case_code:
            continue

        ev_id = str(ev.get("evidence_id") or "")
        if query_evidence_id and ev_id == str(query_evidence_id):
            continue

        c_path = ev.get("file_path") or ev.get("image_path") or ""
        if not c_path:
            continue

        c_mod = detect_modality(c_path)
        if target_mod_upper and target_mod_upper != "ALL" and c_mod != target_mod_upper:
            continue

        cand_info = extract_evidence_content(c_path)
        cand_sha = ev.get("sha256_hash") or (compute_sha256(c_path) if Path(c_path).is_file() else "")
        cmp_res = compare_extracted_items(query_info, cand_info, query_sha=query_sha, cand_sha=cand_sha)

        sim = cmp_res["similarity_score"]
        entry = {
            "evidence_id": ev_id,
            "file_name": ev.get("file_name") or ev.get("filename") or Path(c_path).name,
            "category": ev.get("category") or c_mod,
            "evidence_type": c_mod,
            "similarity_score": sim,
            "similarity_percentage": round(sim * 100.0, 2) if sim is not None else None,
            "matching_method": cmp_res["matching_method"],
            "calibration_group": cmp_res["calibration_group"],
            "same_modality_comparable": cmp_res["same_modality_comparable"],
            "processing_status": cmp_res["processing_status"],
            "sha256_exact_duplicate": cmp_res["sha256_exact_duplicate"],
            "explanation": cmp_res["explanation"],
        }

        if sim is not None:
            scored_results.append(entry)
        else:
            unscored_results.append(entry)

    scored_results.sort(
        key=lambda x: (1 if x["same_modality_comparable"] else 0, float(x["similarity_score"] or 0.0)),
        reverse=True,
    )

    ranked = []
    for idx, item in enumerate(scored_results[:top_k], start=1):
        row = dict(item)
        row["rank"] = idx
        ranked.append(row)

    return {
        "status": "Success",
        "case_id": case_code,
        "query_evidence_id": query_evidence_id,
        "query_filename": Path(query_file_path).name,
        "query_modality": query_info.get("modality"),
        "query_processing_status": q_status,
        "query_metadata": query_info.get("structured_metadata", {}),
        "candidates_evaluated": len(scored_results) + len(unscored_results),
        "scored_count": len(scored_results),
        "unscored_count": len(unscored_results),
        "results": ranked,
        "unscored_items": unscored_results,
        "calibration_note": (
            "Scores are grouped by matching_method and calibration_group "
            "(cbir_visual_0_1 vs text_tfidf_entity_0_1 vs audio_spectral_0_1); "
            "same-modality scores are directly comparable within their algorithm group."
        ),
    }
