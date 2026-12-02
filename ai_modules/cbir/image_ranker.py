# ======================================================
# Digital Evidence EPRA
# Module : CBIR
# File   : image_ranker.py
# Purpose: Rank retrieved evidence images deterministically.
# ======================================================

from cbir_config import DEFAULT_TOP_K, NEAR_DUPLICATE_THRESHOLD
from similarity import classify_match, similarity_level


def duplicate_status(score, is_exact_hash_match=False):
    """
    Conservative duplicate/match label aligned with similarity thresholds.
    Exact Duplicate requires bit-for-bit SHA-256 verification.
    """
    if is_exact_hash_match:
        return "Exact Duplicate"
    if float(score) >= NEAR_DUPLICATE_THRESHOLD:
        return "Duplicate Candidate"
    return classify_match(score, is_exact_hash_match=False)


def rank_images(search_results, threshold=0.0, top_k=DEFAULT_TOP_K):
    """
    Deterministically rank CBIR search results in descending order of similarity,
    assigning rank (1..N) and slicing top_k after full ranking.
    """
    if not isinstance(search_results, list):
        return []

    ranked_results = []
    for result in search_results:
        if not isinstance(result, dict):
            continue
        score = float(result.get("visual_similarity_score", result.get("similarity", 0.0)))
        if score >= float(threshold):
            item = dict(result)
            item["similarity"] = round(score, 4)
            item["visual_similarity_score"] = round(score, 4)
            item["level"] = similarity_level(score)
            item["status"] = duplicate_status(
                score,
                is_exact_hash_match=bool(item.get("sha256_exact_duplicate", False)),
            )
            ranked_results.append(item)

    ranked_results.sort(
        key=lambda x: (-float(x["visual_similarity_score"]), str(x.get("evidence_id", "")))
    )

    for rank, item in enumerate(ranked_results, start=1):
        item["rank"] = rank

    if top_k is not None and int(top_k) > 0:
        return ranked_results[: int(top_k)]
    return ranked_results
