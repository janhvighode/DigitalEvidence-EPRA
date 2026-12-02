# ============================================================
# DIGITAL EVIDENCE EPRA
# MODULE : CBIR
# FILE   : feature_extractor.py
# PURPOSE: Extract, validate, and cache multi-signal visual
#          features from evidence images across all categories.
# ============================================================

import os
import re
from pathlib import Path
from typing import Optional, Tuple

import cv2
import numpy as np

from cbir_config import (
    DEFAULT_FEATURE_FOLDER,
    IMAGE_SIZE,
    ORB_DESCRIPTOR_SIZE,
    ORB_MAX_KEYPOINTS,
    SUPPORTED_EXTENSIONS,
    TOTAL_FEATURE_LEN,
)
from histogram_features import extract_color_histogram
from orb_features import extract_orb_features
from preprocessing import (
    load_image as _load_validated_image,
    normalize_image_channels,
    resize_image,
    validate_image_file,
)

IMAGE_DATASET = "datasets/images"
FEATURE_FOLDER = DEFAULT_FEATURE_FOLDER


def _sanitize_token(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value or "").strip())
    return cleaned.strip("_") or "item"


# ============================================================
# LOAD IMAGE
# ============================================================

def load_image(image_path):
    """
    Validate and load an evidence image, normalizing channels to BGR
    and resizing to the standard CBIR input size without modifying the
    original evidence file on disk.
    """
    image = _load_validated_image(image_path)
    if image is None:
        return None
    return resize_image(image, IMAGE_SIZE)


# ============================================================
# GRAYSCALE / STRUCTURAL FEATURES
# ============================================================

def extract_grayscale_features(image):
    """
    Extract normalized grayscale structural features.
    """
    bgr = normalize_image_channels(image)
    if bgr is None:
        return np.zeros(IMAGE_SIZE[0] * IMAGE_SIZE[1], dtype=np.float32)

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    features = gray.astype(np.float32) / 255.0
    return features.flatten()


# ============================================================
# EDGE FEATURES
# ============================================================

def extract_edge_features(image):
    """
    Extract normalized Canny edge structural features.
    """
    bgr = normalize_image_channels(image)
    if bgr is None:
        return np.zeros(IMAGE_SIZE[0] * IMAGE_SIZE[1], dtype=np.float32)

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 100, 200)
    edges = edges.astype(np.float32) / 255.0
    return edges.flatten()


# ============================================================
# ORB FIXED-SIZE FEATURES
# ============================================================

def extract_orb_features_fixed(image):
    """
    Extract ORB local descriptors and convert into a fixed-size vector.
    Returns an all-zero vector safely when no ORB keypoints are detected.
    """
    _, descriptors = extract_orb_features(image)
    max_length = ORB_MAX_KEYPOINTS * ORB_DESCRIPTOR_SIZE

    if descriptors is None:
        return np.zeros(max_length, dtype=np.float32)

    descriptors = np.asarray(descriptors, dtype=np.float32)
    if descriptors.ndim != 2 or descriptors.shape[0] == 0:
        return np.zeros(max_length, dtype=np.float32)

    descriptors = descriptors[:ORB_MAX_KEYPOINTS]
    feature = descriptors.flatten()

    if len(feature) < max_length:
        feature = np.pad(feature, (0, max_length - len(feature)))
    elif len(feature) > max_length:
        feature = feature[:max_length]

    feature /= 255.0
    return feature.astype(np.float32)


# ============================================================
# COLOR HISTOGRAM
# ============================================================

def extract_histogram_features(image):
    """
    Extract normalized color histogram features.
    """
    features = extract_color_histogram(image)
    if features is None:
        return np.zeros(512, dtype=np.float32)
    return np.asarray(features, dtype=np.float32).flatten()


# ============================================================
# NORMALIZE FEATURE BLOCK
# ============================================================

def normalize_feature_block(features):
    """
    Normalize one feature block using L2 normalization.
    """
    features = np.asarray(features, dtype=np.float32).flatten()
    features = np.nan_to_num(features, nan=0.0, posinf=0.0, neginf=0.0)
    norm = float(np.linalg.norm(features))
    if norm == 0.0:
        return features
    return (features / norm).astype(np.float32)


# ============================================================
# FEATURE EXTRACTION
# ============================================================

def extract_features(image):
    """
    Extract multi-signal visual feature vector:
        1. Grayscale structure (50,176)
        2. Canny edge structure (50,176)
        3. ORB local descriptors (9,600)
        4. Color histogram (512)
    Every block is normalized independently before concatenation.
    """
    bgr = normalize_image_channels(image)
    if bgr is None:
        return None

    if (bgr.shape[1], bgr.shape[0]) != IMAGE_SIZE:
        bgr = resize_image(bgr, IMAGE_SIZE)

    grayscale_features = normalize_feature_block(extract_grayscale_features(bgr))
    edge_features = normalize_feature_block(extract_edge_features(bgr))
    orb_features = normalize_feature_block(extract_orb_features_fixed(bgr))
    histogram_features = normalize_feature_block(extract_histogram_features(bgr))

    combined_features = np.concatenate(
        [grayscale_features, edge_features, orb_features, histogram_features]
    ).astype(np.float32)
    return np.nan_to_num(combined_features, nan=0.0, posinf=0.0, neginf=0.0)


def is_valid_feature_vector(features) -> bool:
    """
    Verify feature vector matches expected dimensionality and contains finite values.
    """
    if features is None:
        return False
    try:
        arr = np.asarray(features, dtype=np.float32).flatten()
        return arr.size == TOTAL_FEATURE_LEN and bool(np.all(np.isfinite(arr)))
    except Exception:
        return False


# ============================================================
# FEATURE PATH GENERATION & CACHING
# ============================================================

def generate_case_feature_path(
    case_id: str,
    evidence_id: str,
    feature_folder: str = FEATURE_FOLDER,
) -> str:
    """
    Generate deterministic case-and-evidence-scoped .npy path.
    """
    safe_case = _sanitize_token(case_id)
    safe_ev = _sanitize_token(evidence_id)
    case_dir = Path(feature_folder) / safe_case
    case_dir.mkdir(parents=True, exist_ok=True)
    return str(case_dir / f"{safe_ev}.npy")


def generate_feature_path(image_path, feature_folder=FEATURE_FOLDER):
    """
    Generate feature path (legacy helper retained for standalone scripts).
    """
    category = os.path.basename(os.path.dirname(image_path))
    filename = os.path.splitext(os.path.basename(image_path))[0].replace(" ", "_")
    evidence_id = "EV_" + filename.upper()
    category_folder = os.path.join(feature_folder, category)
    os.makedirs(category_folder, exist_ok=True)
    feature_path = os.path.join(category_folder, evidence_id + ".npy")
    return evidence_id, feature_path


def save_features(features, image_path, feature_folder=FEATURE_FOLDER):
    """
    Save extracted feature vector.
    """
    if not is_valid_feature_vector(features):
        print(f"Error: Invalid or empty features -> {image_path}")
        return None

    evidence_id, feature_path = generate_feature_path(image_path, feature_folder)
    np.save(feature_path, features)
    return feature_path


def get_or_extract_features(
    image_path: str,
    case_id: Optional[str] = None,
    evidence_id: Optional[str] = None,
    category: Optional[str] = None,
    feature_path: Optional[str] = None,
    expected_sha256: Optional[str] = None,
    description: Optional[str] = None,
    persist: bool = True,
) -> Tuple[Optional[np.ndarray], Optional[str], Optional[str]]:
    """
    Reuse cached .npy features when the underlying image file is unchanged,
    or extract, validate, save, and register features in feature_database.

    Returns
    -------
    (features, resolved_feature_path, error_message)
    """
    is_valid, err = validate_image_file(image_path)
    if not is_valid:
        return None, feature_path, err

    current_sha256 = None
    try:
        from hash_verifier import compute_sha256
        current_sha256 = compute_sha256(image_path)
    except Exception:
        current_sha256 = None

    # Check if cached feature file is valid and matches current file hash
    if feature_path and os.path.isfile(feature_path):
        hash_matches = (
            not expected_sha256
            or not current_sha256
            or str(expected_sha256).lower() == str(current_sha256).lower()
        )
        if hash_matches:
            try:
                cached = np.load(feature_path)
                cached_flat = np.asarray(cached, dtype=np.float32).flatten()
                if is_valid_feature_vector(cached_flat):
                    return cached_flat, feature_path, None
            except Exception:
                pass

    # Extract fresh features without modifying original file
    image = load_image(image_path)
    if image is None:
        return None, feature_path, f"Unable to decode image: {image_path}"

    features = extract_features(image)
    if not is_valid_feature_vector(features):
        return None, feature_path, f"Feature extraction failed for image: {image_path}"

    saved_path = feature_path
    if persist and case_id and evidence_id:
        try:
            target_path = feature_path or generate_case_feature_path(case_id, evidence_id)
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            np.save(target_path, features)
            saved_path = target_path

            from feature_database import insert_feature
            insert_feature(
                case_id=str(case_id),
                evidence_id=str(evidence_id),
                image_path=str(image_path),
                feature_path=str(saved_path),
                category=category,
                sha256_hash=current_sha256,
                description=description,
            )
        except Exception as exc:
            # Caching failure must not break feature extraction itself
            print(f"Warning: Unable to persist cached CBIR features for {evidence_id}: {exc}")

    return features, saved_path, None


# ============================================================
# PROCESS ONE IMAGE / DATASET
# ============================================================

def process_image(image_path, feature_folder=FEATURE_FOLDER):
    """
    Load -> Extract -> Save
    """
    image = load_image(image_path)
    if image is None:
        return None
    features = extract_features(image)
    return save_features(features, image_path, feature_folder)


def process_dataset(image_dataset=IMAGE_DATASET, feature_folder=FEATURE_FOLDER):
    """
    Process every supported image in the local testing dataset.
    """
    if not os.path.exists(image_dataset):
        print(f"Error: Dataset folder not found -> {image_dataset}")
        return

    total_images = 0
    successful_images = 0
    for category in sorted(os.listdir(image_dataset)):
        category_path = os.path.join(image_dataset, category)
        if not os.path.isdir(category_path):
            continue
        for image_name in sorted(os.listdir(category_path)):
            if not image_name.lower().endswith(SUPPORTED_EXTENSIONS):
                continue
            total_images += 1
            image_path = os.path.join(category_path, image_name)
            if process_image(image_path, feature_folder) is not None:
                successful_images += 1

    print(f"Total Images: {total_images}, Successful: {successful_images}")


def validate_feature_file(feature_path):
    """
    Validate a saved .npy feature file.
    """
    if not feature_path or not os.path.exists(feature_path):
        return False
    try:
        features = np.load(feature_path)
        return is_valid_feature_vector(features)
    except Exception:
        return False


if __name__ == "__main__":
    process_dataset()
