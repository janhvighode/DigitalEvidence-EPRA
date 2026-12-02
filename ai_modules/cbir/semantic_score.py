# ======================================================
# Digital Evidence EPRA
# Module : CBIR
# File   : semantic_score.py
# Author : Member 3
# Purpose: Generate normalized CBIR semantic_score (0.0-1.0)
#          for EPRA Semantic Intelligence (SI).
# ======================================================

import math
from typing import Any, Dict, List, Optional

from duplicate_detector import detect_duplicate


def compute_semantic_score(
    classification=None,
    similarity_score=0.0,
    is_exact_hash_match=False,
) -> float:
    """
    Compute a normalized semantic_score in [0.0, 1.0] directly from
    actual CBIR visual similarity results (never random or fixed default).
    """
    if is_exact_hash_match or (classification and "Exact Duplicate" in str(classification)):
        return 1.0

    try:
        score = float(similarity_score)
    except (TypeError, ValueError):
        return 0.0

    if not math.isfinite(score):
        return 0.0

    return round(max(0.0, min(1.0, score)), 4)


def compute_evidence_semantic_score(
    matches: Optional[List[Dict[str, Any]]],
    candidates_compared: int = 0,
    query_valid: bool = True,
) -> Optional[float]:
    """
    Compute the per-evidence Semantic Score (SI) for the EPRA Engine
    from the ranked CBIR comparison results of a query image inside its case.

    Rules:
    - If the query image could not be processed/validated: returns None (EPRA marks PENDING).
    - If valid image has no other eligible image candidates in the case (0 compared)
      or empty matches: returns 0.0 (measured zero visual match).
    - Otherwise returns the highest genuine normalized visual similarity score
      among the retrieved ranked matches in [0.0, 1.0].
    """
    if not query_valid:
        return None

    if candidates_compared <= 0 or not matches:
        return 0.0

    best_score = 0.0
    for item in matches:
        if not isinstance(item, dict):
            continue
        raw = item.get("visual_similarity_score", item.get("similarity", item.get("semantic_score")))
        try:
            val = float(raw)
        except (TypeError, ValueError):
            continue
        if math.isfinite(val):
            clamped = max(0.0, min(1.0, val))
            if clamped > best_score:
                best_score = clamped

    return round(best_score, 4)


def generate_semantic_score(
    evidence_id,
    similarity_score=0.0,
    classification=None,
    is_exact_hash_match=False,
):
    """
    Generate structured semantic score payload for EPRA.
    """
    sem_score = compute_semantic_score(
        classification=classification,
        similarity_score=similarity_score,
        is_exact_hash_match=is_exact_hash_match,
    )

    if not classification:
        dup = detect_duplicate(sem_score, is_exact_hash_match=is_exact_hash_match)
        classification = dup.get("classification", "No Significant Visual Match")

    return {
        "evidence_id": str(evidence_id) if evidence_id else "",
        "semantic_score": sem_score,
        "classification": classification,
        "confidence": "High" if sem_score >= 0.85 else ("Medium" if sem_score >= 0.70 else "Low"),
    }


if __name__ == "__main__":
    for ev_id, sim in [("EV_PERSON2", 0.99), ("EV_GUN1", 0.82), ("EV_CAR1", 0.69), ("EV_LAPTOP1", 0.15)]:
        print(generate_semantic_score(ev_id, sim))
