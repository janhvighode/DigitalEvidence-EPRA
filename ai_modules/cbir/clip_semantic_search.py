# ============================================================
# Digital Evidence EPRA
# Module : CBIR (Dual-Mode Mode B - Semantic Text-to-Image)
# File   : clip_semantic_search.py
# Purpose: Genuine CLIP image-text embedding search within an
#          authorized investigation case without modifying or
#          replacing the 110,464-dim image-based CBIR engine.
# ============================================================

import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageOps

from cbir_config import DEFAULT_FEATURE_FOLDER, DEFAULT_TOP_K, IMAGE_SIZE, SUPPORTED_EXTENSIONS
from feature_database import get_case_evidence, normalize_category, update_clip_feature_path
from preprocessing import validate_image_file

CLIP_MODEL_REPO = os.getenv("CBIR_CLIP_MODEL", "Xenova/clip-vit-base-patch32")
CLIP_EMBEDDING_DIM = 512
CLIP_MAX_TOKENS = 77
CLIP_EOS_TOKEN_ID = 49407
CLIP_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32).reshape(1, 3, 1, 1)
CLIP_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32).reshape(1, 3, 1, 1)

RETRIEVAL_METHOD_LABEL = "CLIP ViT-B/32 Image-Text Semantic Embedding"
FORENSIC_NOTICE = (
    "Semantic text-to-image CBIR results use CLIP joint vision-language embeddings as an "
    "investigative triage aid only. Relevance scores do NOT establish person identity, "
    "device ownership, or evidentiary proof without investigator verification."
)


class CLIPBackendUnavailableError(RuntimeError):
    """Raised cleanly when the CLIP vision-language backend or model files are unavailable."""


_SESSION_LOCK = threading.Lock()
_SESSION_CACHE: Dict[str, Any] = {}


def _is_clip_enabled() -> bool:
    raw = os.getenv("CBIR_CLIP_ENABLED", "true").strip().lower()
    return raw not in ("0", "false", "no", "off", "disabled")


def _is_local_only() -> bool:
    raw = os.getenv("CBIR_CLIP_LOCAL_ONLY", "false").strip().lower()
    return raw in ("1", "true", "yes", "on")


def reset_clip_cache() -> None:
    """Clear cached ONNX runtime sessions and tokenizer (useful for tests)."""
    with _SESSION_LOCK:
        _SESSION_CACHE.clear()


def _safe_filename_component(value: Optional[str], fallback: str) -> str:
    raw = str(value or fallback).strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw)
    return cleaned or fallback


def _default_clip_embedding_path(case_id: Optional[str], evidence_id: Optional[str]) -> Optional[str]:
    if not case_id or not evidence_id:
        return None
    case_dir = Path(DEFAULT_FEATURE_FOLDER) / _safe_filename_component(case_id, "CASE")
    case_dir.mkdir(parents=True, exist_ok=True)
    ev_clean = _safe_filename_component(evidence_id, "EV")
    return str(case_dir / f"{ev_clean}_clip.npy")


def _load_clip_runtime() -> Tuple[Any, Any, Any]:
    """
    Lazy-load CPU ONNX Runtime sessions and tokenizer for Xenova/clip-vit-base-patch32.
    Raises CLIPBackendUnavailableError if disabled, missing dependencies, or offline without cache.
    """
    if not _is_clip_enabled():
        raise CLIPBackendUnavailableError(
            "Semantic CLIP image-text model is disabled (CBIR_CLIP_ENABLED=false)."
        )

    model_repo = os.getenv("CBIR_CLIP_MODEL", CLIP_MODEL_REPO).strip() or CLIP_MODEL_REPO
    local_only = _is_local_only()
    cache_key = f"{model_repo}|local={local_only}"

    with _SESSION_LOCK:
        if cache_key in _SESSION_CACHE:
            return _SESSION_CACHE[cache_key]

        try:
            import onnxruntime as ort
            from huggingface_hub import hf_hub_download
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise CLIPBackendUnavailableError(
                f"CLIP ONNX runtime dependencies are not installed ({exc})."
            ) from exc

        try:
            vision_onnx = hf_hub_download(
                repo_id=model_repo,
                filename="onnx/vision_model_quantized.onnx",
                local_files_only=local_only,
            )
            text_onnx = hf_hub_download(
                repo_id=model_repo,
                filename="onnx/text_model_quantized.onnx",
                local_files_only=local_only,
            )
            tok_file = hf_hub_download(
                repo_id=model_repo,
                filename="tokenizer.json",
                local_files_only=local_only,
            )
        except Exception as exc:
            raise CLIPBackendUnavailableError(
                f"Unable to load CLIP model '{model_repo}': {exc}"
            ) from exc

        try:
            opts = ort.SessionOptions()
            opts.log_severity_level = 3
            vision_sess = ort.InferenceSession(vision_onnx, sess_options=opts, providers=["CPUExecutionProvider"])
            text_sess = ort.InferenceSession(text_onnx, sess_options=opts, providers=["CPUExecutionProvider"])
            tokenizer = Tokenizer.from_file(tok_file)
            tokenizer.enable_truncation(max_length=CLIP_MAX_TOKENS)
            tokenizer.enable_padding(length=CLIP_MAX_TOKENS, pad_id=CLIP_EOS_TOKEN_ID, pad_token="<|endoftext|>")
        except Exception as exc:
            raise CLIPBackendUnavailableError(
                f"Failed to initialize CLIP ONNX sessions for '{model_repo}': {exc}"
            ) from exc

        bundle = (vision_sess, text_sess, tokenizer)
        _SESSION_CACHE[cache_key] = bundle
        return bundle


def get_clip_status() -> Dict[str, Any]:
    """Check whether the CLIP image-text embedding engine is ready."""
    model_repo = os.getenv("CBIR_CLIP_MODEL", CLIP_MODEL_REPO).strip() or CLIP_MODEL_REPO
    try:
        _load_clip_runtime()
        return {
            "available": True,
            "model_name": model_repo,
            "retrieval_method": RETRIEVAL_METHOD_LABEL,
            "embedding_dim": CLIP_EMBEDDING_DIM,
            "reason": "Ready",
        }
    except CLIPBackendUnavailableError as exc:
        return {
            "available": False,
            "model_name": model_repo,
            "retrieval_method": f"{RETRIEVAL_METHOD_LABEL} (Unavailable)",
            "embedding_dim": CLIP_EMBEDDING_DIM,
            "reason": str(exc),
        }


def _preprocess_image_for_clip(image_path: str) -> np.ndarray:
    """Apply canonical CLIP resize-shortest-edge + center-crop + RGB normalization."""
    is_valid, err = validate_image_file(image_path)
    if not is_valid:
        raise ValueError(err or f"Invalid image file: {image_path}")

    with Image.open(image_path) as src:
        img = ImageOps.exif_transpose(src).convert("RGB")
        w, h = img.size
        target = IMAGE_SIZE[0]  # 224
        scale = float(target) / float(min(w, h))
        new_w = max(target, int(round(w * scale)))
        new_h = max(target, int(round(h * scale)))
        img = img.resize((new_w, new_h), Image.Resampling.BICUBIC)
        left = (new_w - target) // 2
        top = (new_h - target) // 2
        img = img.crop((left, top, left + target, top + target))
        arr = np.asarray(img, dtype=np.float32) / 255.0

    tensor = np.transpose(arr, (2, 0, 1))[None, ...]
    return ((tensor - CLIP_MEAN) / CLIP_STD).astype(np.float32)


def extract_clip_image_embedding(image_path: str) -> Optional[np.ndarray]:
    """Compute an L2-normalized 512-dim CLIP image embedding vector."""
    vision_sess, _, _ = _load_clip_runtime()
    pixel_values = _preprocess_image_for_clip(image_path)
    outputs = vision_sess.run(["image_embeds"], {"pixel_values": pixel_values})
    emb = np.asarray(outputs[0][0], dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(emb))
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    return (emb / norm).astype(np.float32)


def extract_clip_text_embedding(query_text: str) -> np.ndarray:
    """Compute an L2-normalized 512-dim CLIP text embedding vector."""
    clean_text = str(query_text or "").strip()
    if not clean_text:
        raise ValueError("Natural-language query text must not be empty.")

    _, text_sess, tokenizer = _load_clip_runtime()
    encoded = tokenizer.encode(clean_text)
    input_ids = np.array([encoded.ids], dtype=np.int64)
    outputs = text_sess.run(["text_embeds"], {"input_ids": input_ids})
    emb = np.asarray(outputs[0][0], dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(emb))
    if not math.isfinite(norm) or norm <= 1e-12:
        raise RuntimeError("CLIP text encoder produced zero/non-finite embedding.")
    return (emb / norm).astype(np.float32)


def get_or_extract_clip_embedding(
    image_path: str,
    case_id: Optional[str] = None,
    evidence_id: Optional[str] = None,
    clip_feature_path: Optional[str] = None,
    persist: bool = True,
) -> Tuple[Optional[np.ndarray], Optional[str], Optional[str], bool]:
    """
    Load a cached 512-dim CLIP embedding or compute + persist it atomically.
    Returns (embedding, clip_feature_path, error_message, was_cached).
    """
    is_valid, err = validate_image_file(image_path)
    if not is_valid:
        return None, None, err or "Invalid image file", False

    target_path = clip_feature_path or _default_clip_embedding_path(case_id, evidence_id)
    if target_path and os.path.isfile(target_path):
        try:
            loaded = np.load(target_path, allow_pickle=False)
            loaded = np.asarray(loaded, dtype=np.float32).reshape(-1)
            if loaded.shape == (CLIP_EMBEDDING_DIM,) and np.all(np.isfinite(loaded)):
                norm = float(np.linalg.norm(loaded))
                if norm > 1e-12:
                    return (loaded / norm).astype(np.float32), target_path, None, True
        except Exception:
            pass

    try:
        emb = extract_clip_image_embedding(image_path)
    except CLIPBackendUnavailableError:
        raise
    except Exception as exc:
        return None, None, f"CLIP image embedding failed: {exc}", False

    if emb is None:
        return None, None, "Failed to extract valid CLIP image embedding.", False

    if persist and target_path:
        try:
            Path(target_path).parent.mkdir(parents=True, exist_ok=True)
            tmp_file = f"{target_path}.tmp.{os.getpid()}.npy"
            np.save(tmp_file, emb)
            os.replace(tmp_file, target_path)
            if case_id and evidence_id:
                try:
                    update_clip_feature_path(str(case_id), str(evidence_id), target_path)
                except Exception:
                    pass
        except Exception:
            target_path = None

    return emb, target_path, None, False


def cosine_to_relevance_score(raw_cosine: float) -> float:
    """
    Calibrate raw CLIP ViT-B/32 cosine similarity (typically ~0.15 floor to ~0.32+ high alignment)
    into a bounded, monotonic [0.0, 1.0] investigative semantic relevance score.
    """
    if not math.isfinite(raw_cosine):
        return 0.0
    scaled = (float(raw_cosine) - 0.15) / (0.32 - 0.15)
    return round(max(0.0, min(1.0, scaled)), 4)


def classify_semantic_relevance(relevance_score: float) -> Tuple[str, str]:
    if relevance_score >= 0.70:
        return "High Semantic Match", "High"
    if relevance_score >= 0.45:
        return "Moderate Semantic Match", "Medium"
    if relevance_score >= 0.20:
        return "Weak Semantic Match", "Low"
    return "Low / Unlikely Semantic Match", "Low"


def search_images_by_semantic_text(
    case_id: str,
    query_text: str,
    case_evidence: Optional[List[Dict[str, Any]]] = None,
    top_k: int = DEFAULT_TOP_K,
    category_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Perform Mode B Text-Based CBIR semantic image-text matching strictly within `case_id`.
    """
    start_ts = time.perf_counter()

    if not case_id or not str(case_id).strip():
        return {
            "status": "Error",
            "processing_status": "ERROR",
            "message": "case_id is mandatory. Cross-case queries are strictly prohibited.",
            "case_id": None,
            "query_text": query_text,
            "retrieval_method": RETRIEVAL_METHOD_LABEL,
            "model_name": CLIP_MODEL_REPO,
            "candidates_compared": 0,
            "results_returned": 0,
            "semantic_score": None,
            "matches": [],
            "results": [],
            "invalid_skipped": [],
            "retrieval_time_ms": 0.0,
            "forensic_notice": FORENSIC_NOTICE,
        }

    case_code = str(case_id).strip()
    clean_query = str(query_text or "").strip()
    if not clean_query:
        return {
            "status": "Error",
            "processing_status": "INVALID_QUERY",
            "message": "Natural-language query text cannot be empty.",
            "case_id": case_code,
            "query_text": "",
            "retrieval_method": RETRIEVAL_METHOD_LABEL,
            "model_name": CLIP_MODEL_REPO,
            "candidates_compared": 0,
            "results_returned": 0,
            "semantic_score": None,
            "matches": [],
            "results": [],
            "invalid_skipped": [],
            "retrieval_time_ms": 0.0,
            "forensic_notice": FORENSIC_NOTICE,
        }

    try:
        k_limit = max(1, min(int(top_k or DEFAULT_TOP_K), 50))
    except (TypeError, ValueError):
        k_limit = DEFAULT_TOP_K

    model_repo = os.getenv("CBIR_CLIP_MODEL", CLIP_MODEL_REPO).strip() or CLIP_MODEL_REPO

    try:
        text_emb = extract_clip_text_embedding(clean_query)
    except CLIPBackendUnavailableError as exc:
        elapsed_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
        return {
            "status": "unavailable",
            "processing_status": "MODEL_UNAVAILABLE",
            "message": str(exc),
            "case_id": case_code,
            "query_text": clean_query,
            "retrieval_method": f"{RETRIEVAL_METHOD_LABEL} (Unavailable)",
            "model_name": model_repo,
            "candidates_compared": 0,
            "results_returned": 0,
            "semantic_score": None,
            "matches": [],
            "results": [],
            "invalid_skipped": [],
            "retrieval_time_ms": elapsed_ms,
            "forensic_notice": FORENSIC_NOTICE,
        }

    if case_evidence is None:
        case_evidence = get_case_evidence(case_code)

    if not case_evidence:
        elapsed_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
        return {
            "status": "No Evidence",
            "processing_status": "NO_CANDIDATES",
            "message": f"No eligible image evidence found in case '{case_code}'.",
            "case_id": case_code,
            "query_text": clean_query,
            "retrieval_method": RETRIEVAL_METHOD_LABEL,
            "model_name": model_repo,
            "candidates_compared": 0,
            "results_returned": 0,
            "semantic_score": 0.0,
            "matches": [],
            "results": [],
            "invalid_skipped": [],
            "retrieval_time_ms": elapsed_ms,
            "forensic_notice": FORENSIC_NOTICE,
        }

    cat_filter_norm = (
        normalize_category(category_filter)
        if category_filter and str(category_filter).strip() and str(category_filter).strip().lower() != "all"
        else None
    )

    scored: List[Dict[str, Any]] = []
    invalid_skipped: List[Dict[str, Any]] = []

    for ev in case_evidence:
        if not isinstance(ev, dict):
            continue
        ev_case = ev.get("case_id")
        if ev_case is not None and str(ev_case).strip() != case_code:
            continue

        ev_id = str(ev.get("evidence_id") or "").strip()
        img_path = str(ev.get("image_path") or ev.get("file_path") or "").strip()
        file_name = str(ev.get("file_name") or (Path(img_path).name if img_path else ev_id))
        if not ev_id or not img_path:
            continue

        ext = Path(img_path).suffix.lower()
        if ext and ext not in SUPPORTED_EXTENSIONS:
            invalid_skipped.append({
                "evidence_id": ev_id,
                "file_name": file_name,
                "reason": f"Unsupported image format '{ext}' for image-text CBIR.",
            })
            continue

        norm_cat = normalize_category(ev.get("category"), img_path)
        if cat_filter_norm and norm_cat.lower() != cat_filter_norm.lower():
            continue

        try:
            img_emb, _, err, was_cached = get_or_extract_clip_embedding(
                image_path=img_path,
                case_id=case_code,
                evidence_id=ev_id,
                clip_feature_path=ev.get("clip_feature_path"),
                persist=True,
            )
        except CLIPBackendUnavailableError as exc:
            elapsed_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
            return {
                "status": "unavailable",
                "processing_status": "MODEL_UNAVAILABLE",
                "message": str(exc),
                "case_id": case_code,
                "query_text": clean_query,
                "retrieval_method": f"{RETRIEVAL_METHOD_LABEL} (Unavailable)",
                "model_name": model_repo,
                "candidates_compared": 0,
                "results_returned": 0,
                "semantic_score": None,
                "matches": [],
                "results": [],
                "invalid_skipped": invalid_skipped,
                "retrieval_time_ms": elapsed_ms,
                "forensic_notice": FORENSIC_NOTICE,
            }

        if img_emb is None:
            invalid_skipped.append({
                "evidence_id": ev_id,
                "file_name": file_name,
                "reason": err or "Invalid or unreadable image file.",
            })
            continue

        raw_cos = float(np.dot(text_emb, img_emb))
        rel_score = cosine_to_relevance_score(raw_cos)
        cls_label, conf_level = classify_semantic_relevance(rel_score)

        scored.append({
            "evidence_id": ev_id,
            "candidate_evidence_id": ev_id,
            "file_name": file_name,
            "category": norm_cat,
            "image_path": img_path,
            "relevance_score": rel_score,
            "relevance_percentage": round(rel_score * 100.0, 2),
            "similarity": rel_score,
            "similarity_percentage": round(rel_score * 100.0, 2),
            "semantic_score": rel_score,
            "raw_clip_cosine": round(raw_cos, 4),
            "classification": cls_label,
            "confidence_level": conf_level,
            "retrieval_method": RETRIEVAL_METHOD_LABEL,
            "model_name": model_repo,
            "clip_embedding_cached": was_cached,
            "verification_required": True,
            "explanation": (
                f"CLIP ViT-B/32 semantic image-text match between query \"{clean_query}\" and "
                f"[{norm_cat}] {file_name}: relevance={rel_score * 100:.1f}% "
                f"(raw cosine={raw_cos:.4f}, confidence={conf_level}). Visual verification required."
            ),
        })

    scored.sort(
        key=lambda x: (-float(x["relevance_score"]), -float(x["raw_clip_cosine"]), str(x["evidence_id"]))
    )

    ranked = []
    for idx, item in enumerate(scored[:k_limit], start=1):
        row = dict(item)
        row["rank"] = idx
        ranked.append(row)

    top_si = round(float(ranked[0]["semantic_score"]), 4) if ranked else (0.0 if not invalid_skipped else None)
    elapsed_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)

    return {
        "status": "Success" if ranked else "no_candidates",
        "processing_status": "MEASURED" if ranked else "NO_VALID_IMAGES",
        "message": (
            f"Semantic text-to-image CBIR ranked {len(ranked)} matches out of {len(scored)} valid case images."
            if ranked
            else "No valid case images were eligible for semantic text matching."
        ),
        "case_id": case_code,
        "query_text": clean_query,
        "category_filter": cat_filter_norm,
        "retrieval_method": RETRIEVAL_METHOD_LABEL,
        "model_name": model_repo,
        "candidates_compared": len(scored),
        "results_returned": len(ranked),
        "semantic_score": top_si,
        "matches": ranked,
        "results": ranked,
        "invalid_skipped": invalid_skipped,
        "retrieval_time_ms": elapsed_ms,
        "forensic_notice": FORENSIC_NOTICE,
    }
