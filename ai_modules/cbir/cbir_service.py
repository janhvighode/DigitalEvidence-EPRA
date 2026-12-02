# ============================================================
# Digital Evidence EPRA
#
# Module : CBIR
# File   : cbir_service.py
# Purpose: Main CBIR investigation pipeline and EPRA
#          Semantic Intelligence (SI) integration bridge.
#
# Author : Member 3 (Trisha)
# ============================================================

import os
from typing import Any, Dict, List, Optional

from cbir_config import DEFAULT_TOP_K
from duplicate_detector import process_duplicate_results
from feature_database import get_case_evidence, normalize_category
from image_search import format_search_results, search_similar_images
from preprocessing import validate_image_file
from relationship_engine import (
    create_graph_edges,
    create_graph_nodes,
    generate_relationships,
    get_graph_relationships,
)
from semantic_score import compute_evidence_semantic_score


FORENSIC_NOTICE = (
    "CBIR results represent visual comparison assistance only. "
    "Similarity does not establish identity, common source, authenticity, "
    "or criminal association. Investigator verification is required."
)


def _error_payload(
    message: str,
    case_id: Optional[str] = None,
    evidence_id: Optional[str] = None,
    status: str = "Error",
    semantic_score: Optional[float] = None,
) -> Dict[str, Any]:
    return {
        "status": status,
        "message": message,
        "case_id": case_id,
        "query_evidence_id": evidence_id,
        "source_evidence": evidence_id,
        "query_category": None,
        "query_image": None,
        "semantic_score": semantic_score,
        "candidates_compared": 0,
        "results_returned": 0,
        "matches": [],
        "relationships": [],
        "graph": {"nodes": [], "edges": []},
        "forensic_notice": FORENSIC_NOTICE,
    }


def run_cbir(
    case_id,
    evidence_id,
    top_k=DEFAULT_TOP_K,
    case_evidence: Optional[List[Dict[str, Any]]] = None,
):
    """
    Execute the complete CBIR pipeline for one image evidence item
    strictly within the selected case (across all supported categories).
    """
    if not case_id:
        return _error_payload("Case ID was not provided.")

    if not evidence_id:
        return _error_payload("Evidence ID was not provided.", case_id=str(case_id))

    case_id = str(case_id).strip()
    evidence_id = str(evidence_id).strip()

    try:
        top_k = int(top_k)
    except (TypeError, ValueError):
        top_k = DEFAULT_TOP_K
    top_k = max(1, min(top_k, 50))

    if case_evidence is None:
        case_evidence = get_case_evidence(case_id)

    if not case_evidence:
        return _error_payload(
            "No evidence was found for the selected case.",
            case_id=case_id,
            evidence_id=evidence_id,
            status="No Evidence",
        )

    query_evidence = None
    for evidence in case_evidence:
        if not isinstance(evidence, dict):
            continue
        current_id = evidence.get("evidence_id")
        if current_id is not None and str(current_id) == evidence_id:
            query_evidence = evidence
            break

    if query_evidence is None:
        return _error_payload(
            "Selected evidence does not belong to the selected case.",
            case_id=case_id,
            evidence_id=evidence_id,
        )

    query_image_path = query_evidence.get("image_path")
    if not query_image_path:
        return _error_payload(
            "Selected evidence does not contain a valid image path.",
            case_id=case_id,
            evidence_id=evidence_id,
        )

    is_valid_img, img_err = validate_image_file(query_image_path)
    if not is_valid_img:
        return _error_payload(
            img_err or "Invalid or corrupted query image.",
            case_id=case_id,
            evidence_id=evidence_id,
        )

    query_category = normalize_category(query_evidence.get("category"), query_image_path)

    # Compare against ALL eligible images in the case first, then slice top_k
    raw_matches = search_similar_images(
        query_image_path=query_image_path,
        case_evidence=case_evidence,
        top_k=None,
        case_id=case_id,
        query_evidence_id=evidence_id,
    )

    formatted_matches = format_search_results(raw_matches)
    all_final_matches = process_duplicate_results(formatted_matches)

    for match in all_final_matches:
        match["source_evidence_id"] = evidence_id
        match["query_image"] = query_image_path
        match["case_id"] = case_id
        match["comparison_type"] = "CBIR visual comparison"
        match["category"] = normalize_category(match.get("category"), match.get("image_path"))
        match["similarity_percentage"] = round(
            float(match.get("visual_similarity_score", match.get("similarity", 0.0))) * 100.0, 2
        )

    candidates_compared = len(all_final_matches)
    ev_semantic_score = compute_evidence_semantic_score(
        matches=all_final_matches,
        candidates_compared=candidates_compared,
        query_valid=True,
    )

    final_matches = all_final_matches[:top_k]

    relationships = generate_relationships(
        source_evidence=evidence_id,
        search_results=final_matches,
    )
    graph_relationships = get_graph_relationships(relationships)
    graph_nodes = create_graph_nodes(graph_relationships)
    graph_edges = create_graph_edges(graph_relationships)

    return {
        "status": "Success" if candidates_compared > 0 else "no_candidates",
        "case_id": case_id,
        "query_evidence_id": evidence_id,
        "source_evidence": evidence_id,
        "query_category": query_category,
        "query_image": query_image_path,
        "comparison_scope": "Selected case evidence only",
        "total_case_evidence": len(case_evidence),
        "candidates_compared": candidates_compared,
        "results_returned": len(final_matches),
        "semantic_score": ev_semantic_score,
        "matches": final_matches,
        "relationships": relationships,
        "graph": {
            "nodes": graph_nodes,
            "edges": graph_edges,
        },
        "forensic_notice": FORENSIC_NOTICE,
    }


def compute_case_image_semantic_scores(
    case_id: str,
    case_evidence: List[Dict[str, Any]],
    top_k: int = DEFAULT_TOP_K,
) -> Dict[str, Dict[str, Any]]:
    """
    Execute case-isolated CBIR across all eligible image items in a case and
    return per-evidence semantic_score + Top-K matches for EPRA integration.
    """
    results_by_id: Dict[str, Dict[str, Any]] = {}
    if not case_id or not case_evidence:
        return results_by_id

    for ev in case_evidence:
        if not isinstance(ev, dict):
            continue
        ev_id = str(ev.get("evidence_id") or "").strip()
        if not ev_id:
            continue
        cbir_res = run_cbir(
            case_id=str(case_id),
            evidence_id=ev_id,
            top_k=top_k,
            case_evidence=case_evidence,
        )
        results_by_id[ev_id] = cbir_res

    return results_by_id


def process_case(case_id, evidence_id, top_k=DEFAULT_TOP_K):
    """
    Backend integration entry point.
    """
    return run_cbir(case_id=case_id, evidence_id=evidence_id, top_k=top_k)


if __name__ == "__main__":
    print("=" * 75)
    print("DIGITAL EVIDENCE EPRA - CBIR COMPLETE PIPELINE")
    print("=" * 75)
    print("CBIR service is ready.")
